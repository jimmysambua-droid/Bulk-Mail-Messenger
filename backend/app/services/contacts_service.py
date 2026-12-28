"""Decides which contacts can be emailed, and why the others can't."""

from ..database.db import Database
from ..models.settings import SheetSource
from ..models.sheets import BulkRequest, Contact, SheetPreview, ValidationResult
from ..utils import addresses, clock
from ..utils.errors import AppError, Conflict
from .settings_service import SettingsService
from .sheets_service import SheetsService, set_first_name
from .template_service import normalize, placeholders, render


class ContactsService:
    def __init__(self, db: Database, sheets: SheetsService, settings: SettingsService):
        self._db = db
        self._sheets = sheets
        self._settings = settings

    def preview(self, source: SheetSource) -> SheetPreview:
        preview = self._sheets.load(source)
        self._assess(preview.contacts)
        return preview

    def _assess(self, contacts: list[Contact]) -> None:
        opted_out = self.opt_outs() | {
            addresses.key(contact.email) for contact in contacts if contact.status_kind == "opted_out" and contact.email
        }
        sent = self._addresses_in("sent")
        in_doubt = self._addresses_in("uncertain")
        first_row: dict[str, int] = {}
        for contact in contacts:
            key = addresses.key(contact.email)
            if not key:
                contact.eligibility, contact.reason = "missing_email", "no email address"
            elif not addresses.is_valid(contact.email):
                contact.eligibility, contact.reason = "invalid_email", "the address isn't valid"
            elif key in opted_out:
                contact.eligibility, contact.reason = "opted_out", "opted out"
            elif key in first_row:
                contact.eligibility, contact.reason = "duplicate", f"same address as row {first_row[key]}"
            elif key in in_doubt:
                contact.eligibility, contact.reason = "unconfirmed", "an earlier email isn't confirmed yet"
            elif contact.status_kind == "sent" or key in sent:
                contact.eligibility, contact.reason = "already_sent", "already emailed"
            if key:
                first_row.setdefault(key, contact.row)

    def select(self, request: BulkRequest) -> tuple[SheetPreview, list[Contact]]:
        """Reads the sheet again and returns the chosen contacts that can still be emailed."""
        preview = self.preview(request.source)
        if preview.mapping["email"] is None:
            raise AppError("No Email column was found. Choose it under “Match columns”.")
        if preview.mapping["status"] is None:
            raise AppError("No Status column was found, so sends couldn't be recorded. Add one, or choose it under “Match columns”.")
        by_row = {contact.row: contact for contact in preview.contacts}
        chosen = []
        for selection in sorted({row.row: row for row in request.rows}.values(), key=lambda row: row.row):
            contact = by_row.get(selection.row)
            if contact is None or addresses.key(contact.email) != addresses.key(selection.email):
                raise Conflict(f"Row {selection.row} has changed since you loaded the contacts. Load them again.", code="sheet_changed")
            if contact.eligibility == "eligible" or (contact.eligibility == "already_sent" and selection.resend):
                if selection.first_name is not None:
                    contact.first_name = selection.first_name.strip()
                    set_first_name(contact.values, contact.first_name)
                chosen.append(contact)
        return preview, chosen

    def validate(self, request: BulkRequest) -> ValidationResult:
        _, chosen = self.select(request)
        known = {normalize(name) for contact in chosen for name in contact.values}
        unknown = [name for name in placeholders(request.subject, request.html) if normalize(name) not in known]
        empty: dict[str, int] = {}
        for contact in chosen:
            for name in render(request.subject, request.html, contact.values).empty:
                empty[name] = empty.get(name, 0) + 1
        return ValidationResult(
            eligible=len(chosen),
            skipped=len(request.rows) - len(chosen),
            unknown_placeholders=unknown if chosen else [],
            empty_placeholders=empty,
            daily_remaining=self.daily_remaining(),
            interval_seconds=self._settings.interval_seconds,
        )

    def daily_remaining(self) -> int:
        since = clock.to_iso(clock.start_of_day(self._settings.timezone))
        row = self._db.one("SELECT COUNT(*) AS sent FROM send_items WHERE state IN ('sent', 'uncertain') AND attempted_at >= ?", (since,))
        return max(0, self._settings.daily_limit - row["sent"])

    # People who don't want email

    def opt_outs(self) -> set[str]:
        return {row["email"] for row in self._db.all("SELECT email FROM opt_outs")}

    def set_opt_out(self, email: str, opted_out: bool) -> None:
        key = addresses.key(email)
        if opted_out:
            self._db.execute("INSERT OR IGNORE INTO opt_outs (email, created_at) VALUES (?, ?)", (key, clock.now_iso()))
        else:
            self._db.execute("DELETE FROM opt_outs WHERE email = ?", (key,))

    def _addresses_in(self, state: str) -> set[str]:
        return {row["email_key"] for row in self._db.all("SELECT DISTINCT email_key FROM send_items WHERE state = ?", (state,))}
