"""What the rest of the app needs from a mail service, whichever protocol it speaks."""

from typing import Protocol

from ..models.mail import (
    AttachmentContent,
    ComposePayload,
    Folder,
    FolderId,
    MessageDetail,
    MessagePage,
    OutgoingEmail,
    Submission,
)
from ..utils.errors import ServiceError


class SendRejected(ServiceError):
    """The service refused this message. It was not sent."""

    code = "send_rejected"


class SendUncertain(ServiceError):
    """The connection broke after the message may have been accepted."""

    code = "send_uncertain"

    def __init__(self) -> None:
        super().__init__(
            "The connection dropped while sending, so it isn't certain the email was sent. "
            "Check Sent Items before sending it again."
        )


class SendingBlocked(ServiceError):
    """The account can't send anything right now: a quota was reached or it is blocked. Nothing was sent."""

    code = "sending_blocked"


class MailProvider(Protocol):
    def folders(self) -> list[Folder]: ...

    def messages(self, folder: FolderId, query: str, cursor: str | None) -> MessagePage: ...

    def message(self, message_id: str) -> MessageDetail: ...

    def attachment(self, message_id: str, attachment_id: str) -> AttachmentContent: ...

    def set_read(self, message_id: str, is_read: bool) -> None: ...

    def delete(self, message_id: str, permanent: bool) -> None: ...

    def save_draft(self, payload: ComposePayload) -> str: ...

    def send_message(self, payload: ComposePayload) -> None: ...

    # Bulk sending is split so that a crash or dropped connection can always be resolved:
    # the identifier from prepare() is stored before submit() is called.

    def prepare(self, email: OutgoingEmail) -> str:
        """Readies one email and returns an identifier that finds it again later. Sends nothing."""
        ...

    def submit(self, identifier: str, email: OutgoingEmail) -> None:
        """Hands the email over. Returns only when the service has accepted it.

        Raises Unreachable, RateLimited, SendRejected, SendingBlocked or NotConnected when it
        certainly wasn't sent, and SendUncertain when it can't tell.
        """
        ...

    def check(self, identifier: str) -> Submission:
        """Looks up whether a submitted email was sent."""
        ...

    def discard(self, identifier: str) -> None:
        """Removes a prepared email that won't be sent."""
        ...

    def close(self) -> None: ...
