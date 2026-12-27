"""Outlook through IMAP and SMTP with an app password, for accounts that still allow it."""

import email
import email.policy
import imaplib
import logging
import re
import smtplib
import ssl
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, formatdate, getaddresses, make_msgid, parsedate_to_datetime
from html import escape

from ..models.mail import (
    FOLDERS,
    Account,
    Address,
    AttachmentContent,
    AttachmentInfo,
    ComposePayload,
    Folder,
    FolderId,
    MessageDetail,
    MessagePage,
    MessageSummary,
    OutgoingEmail,
    Submission,
)
from ..utils import clock
from ..utils import html as markup
from ..utils.errors import AppError, NotConnected, NotFound, RateLimited, ServiceError, Unreachable
from .mail_provider import SendingBlocked, SendRejected, SendUncertain

logger = logging.getLogger("bmm.imap")

PAGE_SIZE = 25
PREVIEW_BYTES = 16_384
TIMEOUT = 30
SPECIAL_USE: dict[str, FolderId] = {"\\drafts": "drafts", "\\sent": "sent", "\\trash": "deleted", "\\junk": "junk"}
COMMON_NAMES: dict[str, FolderId] = {
    "drafts": "drafts",
    "sent": "sent",
    "sent items": "sent",
    "sent mail": "sent",
    "deleted": "deleted",
    "deleted items": "deleted",
    "trash": "deleted",
    "junk": "junk",
    "junk email": "junk",
    "spam": "junk",
}
_LIST_LINE = re.compile(rb'\((?P<flags>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)$')
_REFUSED = (
    "The mail server refused this app password. Microsoft no longer accepts app passwords for Outlook.com, Hotmail "
    "and Live accounts, and most work accounts have them turned off. Use “Sign in with Microsoft” instead."
)


@dataclass(frozen=True)
class MailServers:
    imap_host: str
    smtp_host: str
    imap_port: int = 993
    smtp_port: int = 587
    # Only the tests turn this off, to talk to a server on this computer.
    encrypted: bool = True

    @property
    def saves_sent_copies(self) -> bool:
        """Microsoft's servers file submitted mail in Sent Items themselves."""
        return self.smtp_host.endswith(("outlook.com", "office365.com"))


class ImapSmtpProvider:
    def __init__(self, servers: MailServers, account: Account, password: str):
        self._servers = servers
        self._account = account
        self._password = password
        self._lock = threading.RLock()
        self._imap: imaplib.IMAP4 | None = None
        self._names: dict[FolderId, str] = {}

    def test_connection(self) -> None:
        with self._mailbox():
            pass
        self._smtp_login().quit()

    def close(self) -> None:
        with self._lock:
            self._drop()

    # Folders and reading

    def folders(self) -> list[Folder]:
        result = []
        with self._mailbox() as imap:
            for folder, label in FOLDERS.items():
                name = self._names.get(folder)
                unread = total = 0
                if name:
                    _, data = imap.status(name, "(MESSAGES UNSEEN)")
                    line = data[0] or b""
                    total = int((re.search(rb"MESSAGES (\d+)", line) or [0, 0])[1])
                    unread = int((re.search(rb"UNSEEN (\d+)", line) or [0, 0])[1])
                result.append(Folder(id=folder, name=label, unread=unread, total=total))
        return result

    def messages(self, folder: FolderId, query: str, cursor: str | None) -> MessagePage:
        if cursor and not cursor.isdigit():
            raise AppError("That page link isn't valid. Refresh the list.")
        with self._mailbox() as imap:
            if folder not in self._names:
                return MessagePage(items=[])
            validity = self._select(imap, folder, readonly=True)
            if query:
                # Sent as a literal, so the text can't be read as IMAP commands.
                imap.literal = query.encode()
                _, data = imap.uid("SEARCH", "CHARSET", "UTF-8", "UNDELETED", "TEXT")
            else:
                _, data = imap.uid("SEARCH", "UNDELETED")
            uids = sorted((int(uid) for uid in (data[0] or b"").split()), reverse=True)
            if cursor:
                uids = [uid for uid in uids if uid < int(cursor)]
            page = uids[:PAGE_SIZE]
            if not page:
                return MessagePage(items=[])
            wanted = ",".join(map(str, page))
            _, data = imap.uid("FETCH", wanted, f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{PREVIEW_BYTES}>)")
            found = {uid: (attributes, raw) for uid, attributes, raw in _fetched(data)}
        items = [
            self._summary(folder, validity, uid, *found[uid]) for uid in page if uid in found
        ]
        return MessagePage(items=items, next_cursor=str(page[-1]) if len(uids) > PAGE_SIZE else None)

    def message(self, message_id: str) -> MessageDetail:
        folder, validity, uid = _parse_id(message_id)
        attributes, raw = self._fetch(message_id)
        message = _parse(raw)
        content, attachments = _content(message)
        return MessageDetail(
            **self._summary(folder, validity, uid, attributes, raw).model_dump(exclude={"has_attachments"}),
            has_attachments=bool(attachments),
            cc=_addresses(message, "Cc"),
            html=content,
            attachments=[
                AttachmentInfo(
                    id=str(index),
                    name=part.get_filename() or "attachment",
                    size=len(_payload(part)),
                    content_type=part.get_content_type(),
                )
                for index, part in enumerate(attachments)
            ],
        )

    def attachment(self, message_id: str, attachment_id: str) -> AttachmentContent:
        _, raw = self._fetch(message_id)
        _, attachments = _content(_parse(raw))
        if not attachment_id.isdigit() or int(attachment_id) >= len(attachments):
            raise NotFound("That attachment isn't there any more.")
        part = attachments[int(attachment_id)]
        return AttachmentContent(
            name=part.get_filename() or "attachment", content_type=part.get_content_type(), data=_payload(part)
        )

    def set_read(self, message_id: str, is_read: bool) -> None:
        with self._open(message_id) as (imap, uid):
            imap.uid("STORE", uid, "+FLAGS" if is_read else "-FLAGS", "(\\Seen)")

    def delete(self, message_id: str, permanent: bool) -> None:
        with self._open(message_id) as (imap, uid):
            if permanent:
                self._expunge(imap, uid)
            else:
                trash = self._names.get("deleted")
                if not trash:
                    raise ServiceError("This mailbox has no Deleted Items folder.")
                if "MOVE" in imap.capabilities:
                    _expect(imap.uid("MOVE", uid, trash))
                else:
                    _expect(imap.uid("COPY", uid, trash))
                    self._expunge(imap, uid)

    # Single messages

    def save_draft(self, payload: ComposePayload) -> str:
        draft = self._compose(payload)
        with self._mailbox() as imap:
            name = self._names.get("drafts")
            if not name:
                raise ServiceError("This mailbox has no Drafts folder.")
            _expect(imap.append(name, "(\\Draft \\Seen)", None, draft.as_bytes(policy=email.policy.SMTP)))
            validity = self._select(imap, "drafts")
            _, data = imap.uid("SEARCH", "HEADER", "Message-ID", f'"{draft["Message-ID"]}"')
            uids = (data[0] or b"").split()
            if not uids:
                raise ServiceError("The draft was saved but couldn't be found again. Refresh Drafts.")
        if payload.draft_id:
            self._remove_quietly(payload.draft_id)
        return f"drafts:{validity}:{int(uids[-1])}"

    def send_message(self, payload: ComposePayload) -> None:
        self._transmit(self._compose(payload), payload.to)
        if payload.draft_id:
            self._remove_quietly(payload.draft_id)

    # Bulk sending. The Message-ID is chosen first, so a lost connection can be checked against Sent Items.

    def prepare(self, email: OutgoingEmail) -> str:
        return self._new_message_id()

    def submit(self, identifier: str, email: OutgoingEmail) -> None:
        message = self._build(email.subject, email.html, [formataddr((email.to_name, email.to))], identifier)
        self._transmit(message, [email.to])

    def check(self, identifier: str) -> Submission:
        with self._mailbox() as imap:
            if "sent" in self._names:
                self._select(imap, "sent", readonly=True)
                _, data = imap.uid("SEARCH", "HEADER", "Message-ID", f'"{identifier}"')
                uids = (data[0] or b"").split()
                if uids:
                    _, data = imap.uid("FETCH", uids[-1].decode(), "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (DATE)])")
                    for _, attributes, _raw in _fetched(data):
                        return Submission(state="sent", sent_at=_internal_date(attributes))
        # Not finding a copy doesn't prove the message wasn't delivered.
        return Submission(state="unknown")

    def discard(self, identifier: str) -> None:
        pass  # Nothing was stored on the server.

    # Building and sending

    def _new_message_id(self) -> str:
        return make_msgid(domain=self._account.email.rpartition("@")[2])

    def _build(self, subject: str, html: str, to: list[str], message_id: str | None = None) -> EmailMessage:
        message = EmailMessage()
        name = "" if self._account.name == self._account.email else self._account.name
        message["From"] = formataddr((name, self._account.email))
        if to:
            message["To"] = ", ".join(to)
        message["Subject"] = " ".join(subject.split())
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = message_id or self._new_message_id()
        message.set_content(markup.to_text(html) or " ")
        message.add_alternative(html, subtype="html")
        return message

    def _compose(self, payload: ComposePayload) -> EmailMessage:
        if payload.mode == "new" or not payload.source_id:
            return self._build(payload.subject, payload.html, payload.to)
        source = self.message(payload.source_id)
        original = _parse(self._fetch(payload.source_id)[1])
        sender = f"{source.sender.name} <{source.sender.email}>".strip()
        quote = (
            f'<br><div style="border-top:1px solid #e0e0e0;padding-top:8px"><b>From:</b> {escape(sender)}<br>'
            f"<b>Sent:</b> {escape(str(original.get('Date', '')))}<br>"
            f"<b>To:</b> {escape(', '.join(person.email for person in source.to))}<br>"
            f"<b>Subject:</b> {escape(source.subject)}</div><br>{markup.body_of(source.html)}"
        )
        message = self._build(payload.subject, payload.html + quote, payload.to)
        if payload.mode == "forward":
            for part in _content(original)[1]:
                main, _, sub = part.get_content_type().partition("/")
                message.add_attachment(_payload(part), maintype=main, subtype=sub, filename=part.get_filename() or "attachment")
        elif original.get("Message-ID"):
            message["In-Reply-To"] = str(original["Message-ID"])
            message["References"] = f"{original.get('References', '')} {original['Message-ID']}".strip()
        return message

    def _transmit(self, message: EmailMessage, recipients: list[str]) -> None:
        smtp = self._smtp_login()
        try:
            smtp.send_message(message, self._account.email, recipients)
        except smtplib.SMTPRecipientsRefused as error:
            code, reason = next(iter(error.recipients.values()))
            raise _smtp_error(code, reason) from error
        except smtplib.SMTPResponseException as error:
            raise _smtp_error(error.smtp_code, error.smtp_error) from error
        except (smtplib.SMTPServerDisconnected, OSError) as error:
            raise SendUncertain from error
        finally:
            try:
                smtp.quit()
            except (smtplib.SMTPException, OSError):
                smtp.close()
        if not self._servers.saves_sent_copies:
            self._file_sent_copy(message)

    def _file_sent_copy(self, message: EmailMessage) -> None:
        try:
            with self._mailbox() as imap:
                if "sent" in self._names:
                    imap.append(self._names["sent"], "(\\Seen)", None, message.as_bytes(policy=email.policy.SMTP))
        except AppError:
            logger.warning("The email was sent but no copy could be saved in Sent Items")

    def _smtp_login(self) -> smtplib.SMTP:
        servers = self._servers
        try:
            # Without local_hostname, smtplib looks up this computer's name (slow) and tells the server (private).
            smtp = smtplib.SMTP(servers.smtp_host, servers.smtp_port, local_hostname="[127.0.0.1]", timeout=TIMEOUT)
            if servers.encrypted:
                smtp.starttls(context=ssl.create_default_context())
            smtp.login(self._account.email, self._password)
        except smtplib.SMTPAuthenticationError as error:
            raise NotConnected(_REFUSED, code="sign_in_refused") from error
        except (smtplib.SMTPException, OSError) as error:
            raise Unreachable(f"Can't connect to the outgoing mail server ({servers.smtp_host}).") from error
        return smtp

    # IMAP connection

    @contextmanager
    def _mailbox(self) -> Iterator[imaplib.IMAP4]:
        """The shared connection, reopened if the server closed it while idle."""
        with self._lock:
            if self._imap:
                try:
                    self._imap.noop()
                except (imaplib.IMAP4.error, OSError):
                    self._drop()
            if not self._imap:
                self._imap = self._imap_login()
                self._names = _find_folders(self._imap)
            try:
                yield self._imap
            except (imaplib.IMAP4.abort, OSError) as error:
                self._drop()
                raise ServiceError("The connection to the mail server dropped. Try again.") from error
            except imaplib.IMAP4.error as error:
                self._drop()
                raise ServiceError("The mail server couldn't complete that request.") from error

    def _imap_login(self) -> imaplib.IMAP4:
        servers = self._servers
        try:
            if servers.encrypted:
                context = ssl.create_default_context()
                imap = imaplib.IMAP4_SSL(servers.imap_host, servers.imap_port, ssl_context=context, timeout=TIMEOUT)
            else:
                imap = imaplib.IMAP4(servers.imap_host, servers.imap_port, timeout=TIMEOUT)
        except (TimeoutError, imaplib.IMAP4.error, OSError) as error:
            raise Unreachable(f"Can't connect to the incoming mail server ({servers.imap_host}).") from error
        try:
            imap.login(self._account.email, self._password)
        except imaplib.IMAP4.abort as error:
            raise Unreachable("The mail server closed the connection. Try again.") from error
        except imaplib.IMAP4.error as error:
            imap.shutdown()
            raise NotConnected(_REFUSED, code="sign_in_refused") from error
        return imap

    def _drop(self) -> None:
        if self._imap:
            try:
                self._imap.shutdown()
            except OSError:
                pass
            self._imap = None

    def _select(self, imap: imaplib.IMAP4, folder: FolderId, readonly: bool = False) -> int:
        _expect(imap.select(self._names[folder], readonly=readonly))
        _, data = imap.response("UIDVALIDITY")
        return int(data[0]) if data and data[0] else 0

    @contextmanager
    def _open(self, message_id: str) -> Iterator[tuple[imaplib.IMAP4, str]]:
        folder, validity, uid = _parse_id(message_id)
        with self._mailbox() as imap:
            if folder not in self._names or self._select(imap, folder) != validity:
                raise NotFound("The mailbox has changed. Refresh the list.")
            yield imap, str(uid)

    def _fetch(self, message_id: str) -> tuple[bytes, bytes]:
        with self._open(message_id) as (imap, uid):
            _, data = imap.uid("FETCH", uid, "(UID FLAGS INTERNALDATE BODY.PEEK[])")
            for _, attributes, raw in _fetched(data):
                return attributes, raw
        raise NotFound("That message isn't there any more. It may have been moved or deleted.")

    @staticmethod
    def _expunge(imap: imaplib.IMAP4, uid: str) -> None:
        _expect(imap.uid("STORE", uid, "+FLAGS", "(\\Deleted)"))
        if "UIDPLUS" in imap.capabilities:
            _expect(imap.uid("EXPUNGE", uid))
        else:
            _expect(imap.expunge())

    def _remove_quietly(self, message_id: str) -> None:
        try:
            self.delete(message_id, permanent=True)
        except AppError:
            logger.warning("An old draft couldn't be removed")

    def _summary(self, folder: FolderId, validity: int, uid: int, attributes: bytes, raw: bytes) -> MessageSummary:
        message = _parse(raw)
        sender = _addresses(message, "From")
        content, _ = _content(message)
        return MessageSummary(
            id=f"{folder}:{validity}:{uid}",
            subject=str(message.get("Subject", "")),
            sender=sender[0] if sender else Address(name="", email=""),
            to=_addresses(message, "To"),
            preview=" ".join(markup.to_text(content).split())[:255],
            date=clock.to_iso(_internal_date(attributes) or _header_date(message)),
            is_read=b"\\Seen" in attributes,
            is_draft=folder == "drafts" or b"\\Draft" in attributes,
            has_attachments=message.get_content_type() == "multipart/mixed",
        )


def _expect(answer: tuple[str, list]) -> None:
    if answer[0] != "OK":
        raise ServiceError("The mail server couldn't complete that request.")


def _find_folders(imap: imaplib.IMAP4) -> dict[FolderId, str]:
    """Maps the five folders to their names on this server, by special-use flag and then by name."""
    names: dict[FolderId, str] = {"inbox": "INBOX"}
    by_name: dict[FolderId, str] = {}
    _, lines = imap.list()
    for line in lines:
        match = _LIST_LINE.match(line) if isinstance(line, bytes) else None
        if not match:
            continue
        name = match["name"].decode("ascii", "replace")
        for flag in match["flags"].decode("ascii", "replace").lower().split():
            if flag in SPECIAL_USE:
                names.setdefault(SPECIAL_USE[flag], name)
        plain = name.strip('"').lower()
        if plain in COMMON_NAMES:
            by_name.setdefault(COMMON_NAMES[plain], name)
    return by_name | names


def _parse_id(message_id: str) -> tuple[FolderId, int, int]:
    folder, _, rest = message_id.partition(":")
    validity, _, uid = rest.partition(":")
    if folder not in FOLDERS or not validity.isdigit() or not uid.isdigit():
        raise NotFound("That message isn't there any more.")
    return folder, int(validity), int(uid)


def _fetched(data: list) -> Iterator[tuple[int, bytes, bytes]]:
    """Yields (uid, attributes, body) from imaplib's FETCH answer."""
    for index, part in enumerate(data):
        if not isinstance(part, tuple):
            continue
        # Attributes may come before the body or after it.
        after = data[index + 1] if index + 1 < len(data) and isinstance(data[index + 1], bytes) else b""
        attributes = part[0] + b" " + after
        uid = re.search(rb"UID (\d+)", attributes)
        if uid:
            yield int(uid[1]), attributes, part[1]


def _parse(raw: bytes) -> EmailMessage:
    return email.message_from_bytes(raw, policy=email.policy.default)


def _payload(part: EmailMessage) -> bytes:
    if part.get_content_type() == "message/rfc822":
        return part.get_content().as_bytes()
    return part.get_payload(decode=True) or b""


def _text(part: EmailMessage) -> str:
    try:
        return part.get_content()
    except (LookupError, UnicodeError, KeyError):
        return _payload(part).decode("utf-8", "replace")


def _content(message: EmailMessage) -> tuple[str, list[EmailMessage]]:
    """The message as HTML with inline pictures embedded, and its real attachments."""
    body = message.get_body(("html", "plain"))
    if body is None:
        content = ""
    else:
        text = _text(body)
        content = text if body.get_content_type() == "text/html" else markup.from_text(text)
    attachments = []
    for part in message.walk():
        if part.is_multipart() or part is body:
            continue
        content_id = str(part.get("Content-ID", "")).strip("<> ")
        if content_id and f"cid:{content_id}" in content and part.get_content_maintype() == "image":
            data = "".join(str(part.get_payload()).split())
            if str(part.get("Content-Transfer-Encoding", "")).lower() == "base64":
                content = content.replace(f"cid:{content_id}", f"data:{part.get_content_type()};base64,{data}")
        elif part.get_filename() or part.get_content_disposition() == "attachment":
            attachments.append(part)
    return content, attachments


def _addresses(message: EmailMessage, header: str) -> list[Address]:
    values = [str(value) for value in message.get_all(header, [])]
    return [Address(name=name, email=address) for name, address in getaddresses(values) if address]


def _internal_date(attributes: bytes) -> datetime | None:
    match = re.search(rb'INTERNALDATE "([^"]+)"', attributes)
    if not match:
        return None
    return datetime.strptime(match[1].decode().strip(), "%d-%b-%Y %H:%M:%S %z")


def _header_date(message: EmailMessage) -> datetime:
    try:
        moment = parsedate_to_datetime(str(message["Date"]))
    except (TypeError, ValueError):
        return datetime.fromtimestamp(0, UTC)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _smtp_error(code: int, reason: bytes | str) -> ServiceError:
    text = reason.decode("utf-8", "replace") if isinstance(reason, bytes) else reason
    text = " ".join(text.split())[:300]
    if any(word in text.lower() for word in ("quota", "limit exceeded", "exceeded the", "submissionquota")):
        return SendingBlocked(f"The mail server has stopped this account from sending for now: {text}")
    if 400 <= code < 500:
        return RateLimited(f"The mail server asked to try later: {text}")
    return SendRejected(f"The mail server refused this email: {text}")
