from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .mail import Address, EmailAddress, Html, Subject
from .sheets import BulkRequest

JobStatus = Literal["running", "paused", "stopped", "completed"]
PauseReason = Literal["user", "restart", "daily_limit", "account", "errors"]
SendState = Literal["pending", "prepared", "submitting", "sent", "failed", "uncertain", "cancelled"]
SheetState = Literal["none", "pending", "updated", "failed"]


class Job(BaseModel):
    id: str
    status: JobStatus
    pause_reason: PauseReason | None
    message: str | None
    subject: str
    spreadsheet_title: str
    worksheet: str
    account_email: str
    created_at: str
    finished_at: str | None
    interval_seconds: float
    total: int
    sent: int
    failed: int
    uncertain: int
    cancelled: int
    remaining: int
    current: Address | None
    next_send_at: str | None
    sheet_pending: int
    sheet_failed: int


class JobItem(BaseModel):
    id: int
    row: int
    email: str
    name: str
    subject: str
    state: SendState
    sent_at: str | None
    error: str | None
    sheet_state: SheetState
    sheet_error: str | None
    provider_message_id: str | None


class JobDetail(Job):
    items: list[JobItem]


class SendRequest(BulkRequest):
    # The same ID always means the same send, however often it is submitted.
    request_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")
    confirmed: Literal[True]


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sent: bool


class TemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: Subject
    html: Html


Values = Annotated[dict[str, str], Field(max_length=200)]


class PreviewRequest(TemplateUpdate):
    # None fills placeholders with an example contact.
    values: Values | None = None


class TestRequest(PreviewRequest):
    __test__ = False  # Not a pytest class.

    to: EmailAddress


class OptOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailAddress
    opted_out: bool
