from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .mail import Html, SignInState, Subject
from .settings import ContactField, SheetSource

Eligibility = Literal["eligible", "missing_email", "invalid_email", "duplicate", "already_sent", "opted_out", "unconfirmed"]
StatusKind = Literal["empty", "not_contacted", "sent", "opted_out", "note"]


class GoogleStatus(BaseModel):
    connected: bool
    email: str | None = None
    oauth_configured: bool
    sign_in: SignInState


class SpreadsheetFile(BaseModel):
    id: str
    name: str
    modified: str | None = None


class Worksheet(BaseModel):
    id: int
    title: str
    row_count: int


class SpreadsheetInfo(BaseModel):
    id: str
    title: str
    worksheets: list[Worksheet]


class SheetColumn(BaseModel):
    index: int
    letter: str
    header: str


class Contact(BaseModel):
    row: int
    email: str
    name: str
    first_name: str = ""
    values: dict[str, str]
    status: str
    status_kind: StatusKind
    eligibility: Eligibility = "eligible"
    reason: str | None = None


class SheetPreview(BaseModel):
    title: str
    worksheet: str
    columns: list[SheetColumn]
    mapping: dict[ContactField, int | None]
    start_row: int
    end_row: int
    contacts: list[Contact]


class RowSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row: int = Field(ge=1)
    # What the person saw when choosing, so a sheet that changed since can't redirect an email.
    email: str = Field(max_length=254)
    resend: bool = False
    # Replaces the first name taken from the sheet. None keeps it.
    first_name: str | None = Field(default=None, max_length=100)


class BulkRequest(BaseModel):
    """The contacts and the email chosen for a bulk send."""

    model_config = ConfigDict(extra="forbid")

    source: SheetSource
    subject: Subject
    html: Html
    rows: list[RowSelection] = Field(min_length=1, max_length=5000)


class ValidationResult(BaseModel):
    eligible: int
    skipped: int
    unknown_placeholders: list[str]
    empty_placeholders: dict[str, int]
    daily_remaining: int
    interval_seconds: float
