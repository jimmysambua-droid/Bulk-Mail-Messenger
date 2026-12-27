"""The bulk sending engine.

How duplicates are prevented:

1. Each recipient is a row in send_items. Its state is committed to disk before and after
   every step, so a crash can't lose track of what happened.
2. The mail service's identifier for the email is saved before the email is handed over.
3. An email whose result is unknown (dropped connection, crash) is never sent again blindly.
   It becomes "uncertain" and is looked up by that identifier. Only a definite "not sent"
   puts it back in the queue. Otherwise a person decides.
4. The database allows an address to be queued or in doubt only once, across all jobs.

Status cells are updated by a second thread with its own retries, so a problem with the
sheet never leads to sending an email again.
"""

import logging
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta

from ..database.db import Database
from ..models.jobs import Job, JobDetail, JobItem, PauseReason, SendRequest
from ..models.mail import Address, OutgoingEmail
from ..security.secrets import KeychainUnavailable
from ..utils import addresses, clock, status
from ..utils.errors import AppError, Conflict, NotConnected, NotFound, RateLimited, Unreachable
from .contacts_service import ContactsService
from .email_service import clean_unknown
from .mail_provider import MailProvider, SendingBlocked, SendUncertain
from .outlook_service import OutlookService
from .settings_service import SettingsService
from .sheets_service import SheetsService, SheetWriteFailed
from .template_service import render

logger = logging.getLogger("bmm.sending")

MAX_FAILURES_IN_A_ROW = 5
COUNTS = """
    COUNT(*) AS total,
    COALESCE(SUM(state = 'sent'), 0) AS sent,
    COALESCE(SUM(state = 'failed'), 0) AS failed,
    COALESCE(SUM(state = 'uncertain'), 0) AS uncertain,
    COALESCE(SUM(state = 'cancelled'), 0) AS cancelled,
    COALESCE(SUM(state IN ('pending', 'prepared', 'submitting')), 0) AS remaining,
    COALESCE(SUM(sheet_state = 'pending'), 0) AS sheet_pending,
    COALESCE(SUM(sheet_state = 'failed'), 0) AS sheet_failed
"""


class SendingService:
    # Seconds. Tests shorten these.
    settle_delays = (2.0, 5.0, 10.0)
    retry_delays = (5.0, 15.0, 45.0, 120.0)
    sheet_retry_delays = (5.0, 30.0, 120.0, 600.0)

    def __init__(
        self,
        db: Database,
        outlook: OutlookService,
        sheets: SheetsService,
        contacts: ContactsService,
        settings: SettingsService,
    ):
        self._db = db
        self._outlook = outlook
        self._sheets = sheets
        self._contacts = contacts
        self._settings = settings
        self._changed = threading.Condition()
        self._closing = False
        # Held while one email is being handed over or looked up.
        self._item_lock = threading.Lock()
        self._current: Address | None = None
        self._next_send_at: datetime | None = None
        self._not_before: datetime | None = None
        self._failures = 0
        self._retries = 0
        self.version = 0
        self._threads: list[threading.Thread] = []

    # Lifecycle

    def start(self) -> None:
        """Picks up after a shutdown or crash. Nothing is sent until a person resumes the job."""
        with self._db.transaction():
            self._db.execute("UPDATE send_items SET state = 'uncertain' WHERE state = 'submitting'")
            self._db.execute(
                "UPDATE jobs SET status = 'paused', pause_reason = 'restart', message = ? WHERE status = 'running'",
                ("The app closed while sending. Nothing was lost. Resume when you're ready.",),
            )
        for name, target in (("sender", self._send_loop), ("sheet-writer", self._sheet_loop)):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def close(self) -> None:
        """Lets an email that is being handed over finish, then stops."""
        self._closing = True
        self._notify()
        for thread in self._threads:
            thread.join(20)

    @property
    def closing(self) -> bool:
        return self._closing

    def _notify(self) -> None:
        with self._changed:
            self.version += 1
            self._changed.notify_all()

    # Jobs

    def create(self, request: SendRequest) -> Job:
        if existing := self._db.one("SELECT id FROM jobs WHERE request_id = ?", (request.request_id,)):
            return self.job(existing["id"])
        account, _ = self._outlook.session()
        if self._db.one("SELECT 1 FROM jobs WHERE status IN ('running', 'paused')"):
            raise Conflict("Another send is still open. Finish or stop it first.")
        if not request.subject.strip():
            raise AppError("Add a subject before sending.")
        preview, chosen = self._contacts.select(request)
        if not chosen:
            raise AppError("None of the chosen contacts can be emailed.")
        emails = [render(request.subject, request.html, contact.values) for contact in chosen]
        if unknown := emails[0].unknown:
            raise AppError(f"No column matches {clean_unknown(unknown)}. Fix the template, or match the column.")

        job_id = uuid.uuid4().hex
        try:
            with self._db.transaction():
                self._db.execute(
                    "INSERT INTO jobs (id, request_id, status, subject, account_email, spreadsheet_id, spreadsheet_title,"
                    " sheet_id, worksheet, email_column, status_column, header_row, created_at)"
                    " VALUES (?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        job_id,
                        request.request_id,
                        request.subject.strip(),
                        account.email,
                        request.source.spreadsheet_id,
                        preview.title,
                        request.source.sheet_id,
                        preview.worksheet,
                        preview.mapping["email"],
                        preview.mapping["status"],
                        request.source.header_row,
                        clock.now_iso(),
                    ),
                )
                for contact, email in zip(chosen, emails, strict=True):
                    self._db.execute(
                        "INSERT INTO send_items (job_id, row_number, email, email_key, name, subject, html)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (job_id, contact.row, contact.email, addresses.key(contact.email), contact.name, email.subject, email.html),
                    )
        except sqlite3.IntegrityError as error:
            if existing := self._db.one("SELECT id FROM jobs WHERE request_id = ?", (request.request_id,)):
                return self.job(existing["id"])  # The same request arrived twice at once.
            raise Conflict("One of these contacts is already part of another send. Load the contacts again.") from error
        self._reset_counters()
        self._notify()
        return self.job(job_id)

    def pause(self, job_id: str) -> Job:
        self._require(job_id)
        self._pause(job_id, "user", None)
        return self.job(job_id)

    def resume(self, job_id: str) -> Job:
        job = self._require(job_id)
        if job["status"] == "paused":
            account, _ = self._outlook.session()
            if addresses.key(account.email) != addresses.key(job["account_email"]):
                raise Conflict(f"This send was started from {job['account_email']}. Connect that account to resume it.")
            self._reset_counters()
            # Look up emails in doubt once more before continuing.
            self._db.execute("UPDATE send_items SET error = NULL WHERE job_id = ? AND state = 'uncertain'", (job_id,))
            self._db.execute(
                "UPDATE jobs SET status = 'running', pause_reason = NULL, message = NULL WHERE id = ? AND status = 'paused'",
                (job_id,),
            )
            self._notify()
        return self.job(job_id)

    def stop(self, job_id: str) -> Job:
        self._require(job_id)
        with self._db.transaction():
            stopped = self._db.execute(
                "UPDATE jobs SET status = 'stopped', pause_reason = NULL, message = NULL, finished_at = ?"
                " WHERE id = ? AND status IN ('running', 'paused')",
                (clock.now_iso(), job_id),
            ).rowcount
            prepared = self._db.all("SELECT * FROM send_items WHERE job_id = ? AND state = 'prepared'", (job_id,))
            if stopped:
                self._db.execute(
                    "UPDATE send_items SET state = 'cancelled', html = '' WHERE job_id = ? AND state IN ('pending', 'prepared')",
                    (job_id,),
                )
        self._notify()
        if stopped:
            for item in prepared:
                self._discard(item["provider_message_id"])
        return self.job(job_id)

    def jobs(self) -> list[Job]:
        return [self.job(row["id"]) for row in self._db.all("SELECT id FROM jobs ORDER BY rowid DESC LIMIT 50")]

    def latest(self) -> Job | None:
        row = self._db.one("SELECT id FROM jobs ORDER BY rowid DESC LIMIT 1")
        return self.job(row["id"]) if row else None

    def job(self, job_id: str) -> Job:
        job = self._require(job_id)
        counts = self._db.one(f"SELECT {COUNTS} FROM send_items WHERE job_id = ?", (job_id,))
        running = job["status"] == "running"
        return Job(
            **{key: job[key] for key in job.keys() if key in Job.model_fields},
            **dict(counts),
            interval_seconds=self._settings.interval_seconds,
            current=self._current if running else None,
            next_send_at=clock.to_iso(self._next_send_at) if running and self._next_send_at else None,
        )

    def detail(self, job_id: str) -> JobDetail:
        items = self._db.all("SELECT *, row_number AS row FROM send_items WHERE job_id = ? ORDER BY id", (job_id,))
        return JobDetail(
            **self.job(job_id).model_dump(),
            items=[JobItem(**{key: item[key] for key in item.keys() if key in JobItem.model_fields}) for item in items],
        )

    def _require(self, job_id: str) -> sqlite3.Row:
        job = self._db.one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        if job is None:
            raise NotFound("That send isn't in the history.")
        return job

    def _pause(self, job_id: str, reason: PauseReason, message: str | None) -> None:
        self._db.execute(
            "UPDATE jobs SET status = 'paused', pause_reason = ?, message = ? WHERE id = ? AND status = 'running'",
            (reason, message, job_id),
        )
        self._notify()

    def _reset_counters(self) -> None:
        self._failures = self._retries = 0
        self._not_before = None

    # Emails whose result isn't known

    def recheck(self, job_id: str) -> Job:
        """Looks up every uncertain email of a job again."""
        self._require(job_id)
        with self._item_lock:
            _, provider = self._outlook.session()
            for item in self._db.all("SELECT * FROM send_items WHERE job_id = ? AND state = 'uncertain'", (job_id,)):
                self._look_up(provider, item)
        self._notify()
        return self.job(job_id)

    def resolve(self, item_id: int, sent: bool) -> Job:
        """Records a person's answer after they checked Sent Items themselves."""
        with self._item_lock:
            item = self._db.one("SELECT * FROM send_items WHERE id = ?", (item_id,))
            if item is None:
                raise NotFound("That email isn't in the history.")
            if item["state"] != "uncertain":
                raise Conflict("The result of that email is already known.")
            if sent:
                self._mark_sent(item, clock.parse_iso(item["attempted_at"]))
            else:
                self._set_state(item, "failed", "Marked as not sent. Load the contact again to retry.")
        self._notify()
        return self.job(item["job_id"])

    def _look_up(self, provider: MailProvider, item: sqlite3.Row) -> str:
        """Asks the mail service what happened, and records a definite answer."""
        result = provider.check(item["provider_message_id"])
        if result.state == "sent":
            self._mark_sent(item, result.sent_at or clock.parse_iso(item["attempted_at"]))
        elif result.state == "not_sent":
            if self._require(item["job_id"])["status"] in ("running", "paused"):
                self._set_state(item, "prepared")
            else:
                self._set_state(item, "failed", "It wasn't sent. Load the contact again to retry.")
                self._discard(item["provider_message_id"])
        return result.state

    # Sending thread

    def _send_loop(self) -> None:
        while not self._closing:
            seen = self.version
            job = self._db.one("SELECT * FROM jobs WHERE status = 'running'")
            if job is None:
                self._current = self._next_send_at = None
                with self._changed:
                    if self.version == seen and not self._closing:
                        self._changed.wait(30)
                continue
            try:
                self._step(job)
            except Exception:
                logger.exception("Unexpected problem while sending")
                self._db.execute("UPDATE send_items SET state = 'uncertain' WHERE job_id = ? AND state = 'submitting'", (job["id"],))
                self._pause(job["id"], "errors", "Something unexpected went wrong, so sending was paused. The details are in the app's log.")

    def _step(self, job: sqlite3.Row) -> None:
        """Moves the job on by one email, or by one wait."""
        try:
            account, provider = self._outlook.session()
        except AppError as error:
            return self._pause(job["id"], "account", error.message)
        if addresses.key(account.email) != addresses.key(job["account_email"]):
            return self._pause(job["id"], "account", f"This send belongs to {job['account_email']}. Connect that account to resume it.")

        item = self._db.one(
            "SELECT * FROM send_items WHERE job_id = ? AND state IN ('pending', 'prepared') ORDER BY id LIMIT 1", (job["id"],)
        )
        # After a restart, find out about emails in doubt before sending anything new.
        doubtful = self._db.all(
            "SELECT * FROM send_items WHERE job_id = ? AND state = 'uncertain' AND error IS NULL ORDER BY id", (job["id"],)
        )
        if doubtful:
            with self._item_lock:
                for entry in doubtful:
                    self._settle(job, provider, entry)
            return self._notify()
        if item is None:
            self._db.execute(
                "UPDATE jobs SET status = 'completed', finished_at = ? WHERE id = ? AND status = 'running'", (clock.now_iso(), job["id"])
            )
            return self._notify()
        if self._contacts.daily_remaining() == 0:
            limit = self._settings.daily_limit
            return self._pause(
                job["id"], "daily_limit", f"Today's limit of {limit} emails is reached. Resume tomorrow, or raise it in Settings."
            )
        if self._wait_for_turn(job["id"]):
            with self._item_lock:
                self._send(job, provider, item)
            self._current = None
            self._notify()

    def _wait_for_turn(self, job_id: str) -> bool:
        """Waits out the interval since the last email. Returns False if the job was paused or stopped meanwhile."""
        last = self._db.one("SELECT MAX(attempted_at) AS at FROM send_items")["at"]
        while not self._closing and self._is_running(job_id):
            due = clock.parse_iso(last) + timedelta(seconds=self._settings.interval_seconds) if last else clock.now()
            if self._not_before:
                due = max(due, self._not_before)
            remaining = (due - clock.now()).total_seconds()
            if remaining <= 0:
                self._next_send_at = None
                return True
            if self._next_send_at != due:
                self._next_send_at = due
                self._notify()
            with self._changed:
                self._changed.wait(min(remaining, 1.0))
        self._next_send_at = None
        return False

    def _is_running(self, job_id: str) -> bool:
        return self._db.one("SELECT 1 FROM jobs WHERE id = ? AND status = 'running'", (job_id,)) is not None

    def _send(self, job: sqlite3.Row, provider: MailProvider, item: sqlite3.Row) -> None:
        if item["email_key"] in self._contacts.opt_outs():
            self._set_state(item, "cancelled", "Opted out")
            return self._discard(item["provider_message_id"])
        self._current = Address(name=item["name"], email=item["email"])
        self._notify()
        email = OutgoingEmail(to=item["email"], to_name=item["name"], subject=item["subject"], html=item["html"])
        try:
            identifier = item["provider_message_id"]
            if item["state"] == "pending":
                identifier = provider.prepare(email)
                saved = self._db.execute(
                    "UPDATE send_items SET state = 'prepared', provider_message_id = ? WHERE id = ? AND state = 'pending'",
                    (identifier, item["id"]),
                ).rowcount
                if not saved:  # Stopped in the meantime.
                    return self._discard(identifier)

            # The point of no return. This is on disk before the email leaves, and it can't happen
            # if the job was paused or stopped a moment ago.
            claimed = self._db.execute(
                "UPDATE send_items SET state = 'submitting', attempted_at = ?, error = NULL WHERE id = ? AND state = 'prepared'"
                " AND EXISTS (SELECT 1 FROM jobs WHERE id = job_id AND status = 'running')",
                (clock.now_iso(), item["id"]),
            ).rowcount
            if not claimed:
                return None
            provider.submit(identifier, email)
        except SendUncertain:
            self._db.execute("UPDATE send_items SET state = 'uncertain' WHERE id = ?", (item["id"],))
            self._notify()
            return self._settle(job, provider, self._item(item["id"]))
        except (Unreachable, RateLimited) as error:
            self._put_back(item)
            return self._try_later(job, error)
        except (NotConnected, SendingBlocked, KeychainUnavailable) as error:
            self._put_back(item)
            return self._pause(job["id"], "account", error.message)
        except AppError as error:
            self._set_state(item, "failed", error.message)
            self._discard(self._item(item["id"])["provider_message_id"])
            self._failures += 1
            if self._failures >= MAX_FAILURES_IN_A_ROW:
                self._pause(job["id"], "errors", f"{self._failures} emails in a row failed, so sending was paused. See the details for why.")
            return None
        self._mark_sent(item, clock.now())
        self._failures = self._retries = 0

    def _settle(self, job: sqlite3.Row, provider: MailProvider, item: sqlite3.Row) -> None:
        """Finds out what happened to an email in doubt. Never sends."""
        for delay in self.settle_delays:
            with self._changed:
                self._changed.wait_for(lambda: self._closing, delay)
            if self._closing:
                return  # Still uncertain on disk, so it is looked up again next time.
            try:
                result = provider.check(item["provider_message_id"])
            except AppError as error:
                logger.warning("Couldn't look up an email in doubt: %s", error.code)
                continue
            if result.state == "sent":
                self._retries = 0
                return self._mark_sent(item, result.sent_at or clock.parse_iso(item["attempted_at"]))
            if result.state == "unknown":
                break
        else:
            # Every look showed an unsent draft. (Or no look worked, in which case the last one decides.)
            try:
                answer = self._look_up(provider, item)
                if answer == "sent":
                    return None
                if answer == "not_sent":
                    return self._try_later(job, Unreachable("The connection to Outlook keeps dropping."))
            except AppError:
                pass
        self._db.execute(
            "UPDATE send_items SET error = ? WHERE id = ? AND state = 'uncertain'",
            ("The connection dropped while sending, and the mail service can't confirm the result.", item["id"]),
        )

    def _try_later(self, job: sqlite3.Row, error: AppError) -> None:
        if self._retries >= len(self.retry_delays):
            return self._pause(job["id"], "errors", f"{error.message} Sending is paused; resume it when the problem is solved.")
        delay = self.retry_delays[self._retries]
        if isinstance(error, RateLimited):
            delay = max(delay, error.retry_after)
        self._retries += 1
        self._not_before = clock.now() + timedelta(seconds=delay)

    # Recording results

    def _item(self, item_id: int) -> sqlite3.Row:
        return self._db.one("SELECT * FROM send_items WHERE id = ?", (item_id,))

    def _mark_sent(self, item: sqlite3.Row, moment: datetime) -> None:
        self._db.execute(
            "UPDATE send_items SET state = 'sent', sent_at = ?, error = NULL, html = '', sheet_state = 'pending' WHERE id = ?",
            (clock.to_iso(moment), item["id"]),
        )
        self._notify()

    def _set_state(self, item: sqlite3.Row, state: str, error: str | None = None) -> None:
        self._db.execute("UPDATE send_items SET state = ?, error = ? WHERE id = ?", (state, error, item["id"]))

    def _put_back(self, item: sqlite3.Row) -> None:
        """Returns an email that certainly wasn't sent to the queue, unless the job was stopped."""
        self._db.execute(
            "UPDATE send_items SET state = CASE"
            " WHEN (SELECT status FROM jobs WHERE id = job_id) = 'stopped' THEN 'cancelled'"
            " WHEN provider_message_id IS NULL THEN 'pending' ELSE 'prepared' END"
            " WHERE id = ? AND state IN ('pending', 'prepared', 'submitting')",
            (item["id"],),
        )

    def _discard(self, identifier: str | None) -> None:
        if not identifier:
            return
        try:
            self._outlook.provider().discard(identifier)
        except AppError as error:
            logger.warning("A leftover draft couldn't be removed: %s", error.code)

    # Sheet thread

    def retry_sheet(self, job_id: str) -> Job:
        self._require(job_id)
        self._db.execute(
            "UPDATE send_items SET sheet_state = 'pending', sheet_attempts = 0, sheet_retry_at = NULL"
            " WHERE job_id = ? AND sheet_state IN ('pending', 'failed')",
            (job_id,),
        )
        self._notify()
        return self.job(job_id)

    def _sheet_loop(self) -> None:
        while not self._closing:
            seen = self.version
            item = self._db.one(
                "SELECT i.*, j.spreadsheet_id, j.sheet_id, j.email_column, j.status_column, j.header_row"
                " FROM send_items i JOIN jobs j ON j.id = i.job_id"
                " WHERE i.sheet_state = 'pending' AND (i.sheet_retry_at IS NULL OR i.sheet_retry_at <= ?) ORDER BY i.id LIMIT 1",
                (clock.now_iso(),),
            )
            if item is None:
                with self._changed:
                    if self.version == seen and not self._closing:
                        self._changed.wait(1.0)
                continue
            self._write_status(item)
            self._notify()

    def _write_status(self, item: sqlite3.Row) -> None:
        text = status.sent_text(clock.parse_iso(item["sent_at"]), self._settings.timezone)
        try:
            self._sheets.write_sent_status(
                book=item["spreadsheet_id"],
                sheet_id=item["sheet_id"],
                row=item["row_number"],
                email=item["email"],
                email_column=item["email_column"],
                status_column=item["status_column"],
                header_row=item["header_row"],
                text=text,
            )
        except (SheetWriteFailed, NotConnected, NotFound) as error:
            return self._sheet_failed(item, error.message, give_up=True)
        except AppError as error:
            return self._sheet_failed(item, error.message, give_up=item["sheet_attempts"] >= len(self.sheet_retry_delays))
        except Exception:
            logger.exception("Unexpected problem while updating the sheet")
            return self._sheet_failed(item, "Something unexpected went wrong. The details are in the app's log.", give_up=True)
        self._db.execute(
            "UPDATE send_items SET sheet_state = 'updated', sheet_error = NULL, sheet_retry_at = NULL WHERE id = ?", (item["id"],)
        )

    def _sheet_failed(self, item: sqlite3.Row, message: str, give_up: bool) -> None:
        delay = 0.0 if give_up else self.sheet_retry_delays[item["sheet_attempts"]]
        self._db.execute(
            "UPDATE send_items SET sheet_state = ?, sheet_error = ?, sheet_attempts = sheet_attempts + 1, sheet_retry_at = ? WHERE id = ?",
            ("failed" if give_up else "pending", message, clock.to_iso(clock.now() + timedelta(seconds=delay)), item["id"]),
        )
