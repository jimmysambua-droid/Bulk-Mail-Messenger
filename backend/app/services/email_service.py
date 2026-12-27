"""Single emails from the composer: drafts, replies, new messages and tests."""

from collections.abc import Iterable

from ..models.mail import ComposePayload
from ..utils.errors import AppError
from ..utils.html import email_document
from .outlook_service import OutlookService
from .template_service import EXAMPLE_CONTACT, placeholders, render


def clean_unknown(names: Iterable[str]) -> str:
    return ", ".join(f"{{{{{name}}}}}" for name in names)


class EmailService:
    def __init__(self, outlook: OutlookService):
        self._outlook = outlook

    def save_draft(self, payload: ComposePayload) -> str:
        return self._outlook.provider().save_draft(payload)

    def send(self, payload: ComposePayload) -> None:
        if not payload.to:
            raise AppError("Add at least one recipient.")
        if left := placeholders(payload.subject, payload.html):
            raise AppError(
                f"This email still has {clean_unknown(left)}. Replace it, or use Google Sheets to send to your contacts."
            )
        self._outlook.provider().send_message(payload.model_copy(update={"html": email_document(payload.html)}))

    def send_test(self, to: str, subject: str, markup: str, values: dict[str, str] | None) -> None:
        email = render(subject, markup, EXAMPLE_CONTACT if values is None else values)
        self._outlook.provider().send_message(ComposePayload(to=[to], subject=f"[Test] {email.subject}", html=email.html))
