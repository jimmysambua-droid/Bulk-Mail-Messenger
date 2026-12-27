from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr

from ..utils.addresses import is_valid

FolderId = Literal["inbox", "drafts", "sent", "deleted", "junk"]
FOLDERS: dict[FolderId, str] = {
    "inbox": "Inbox",
    "drafts": "Drafts",
    "sent": "Sent Items",
    "deleted": "Deleted Items",
    "junk": "Junk Email",
}


def _check_address(value: str) -> str:
    value = value.strip()
    if not is_valid(value):
        raise ValueError(f"“{value}” isn't a valid email address.")
    return value


EmailAddress = Annotated[str, AfterValidator(_check_address)]


class SignInState(BaseModel):
    state: Literal["idle", "waiting", "failed"] = "idle"
    error: str | None = None


class ConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["oauth", "app_password"]
    email: str = Field(default="", max_length=254)
    password: SecretStr = Field(default=SecretStr(""), max_length=512)


class ConnectResult(BaseModel):
    auth_url: str | None = None
    connected: bool = False


class OutlookStatus(BaseModel):
    connected: bool
    method: Literal["oauth", "app_password"] | None = None
    email: str | None = None
    name: str | None = None
    oauth_configured: bool
    sign_in: SignInState


class Account(BaseModel):
    method: Literal["oauth", "app_password"]
    email: str
    name: str


class Folder(BaseModel):
    id: FolderId
    name: str
    unread: int
    total: int


class Address(BaseModel):
    name: str
    email: str


class MessageSummary(BaseModel):
    id: str
    subject: str
    sender: Address
    to: list[Address]
    preview: str
    date: str
    is_read: bool
    is_draft: bool
    has_attachments: bool


class AttachmentInfo(BaseModel):
    id: str
    name: str
    size: int
    content_type: str


class MessageDetail(MessageSummary):
    cc: list[Address]
    html: str
    attachments: list[AttachmentInfo]


class MessagePage(BaseModel):
    items: list[MessageSummary]
    next_cursor: str | None = None


class MessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_read: bool


class AttachmentContent(BaseModel):
    name: str
    content_type: str
    data: bytes


Subject = Annotated[str, Field(max_length=500)]
Html = Annotated[str, Field(max_length=1_000_000)]


class ComposePayload(BaseModel):
    """A single message written in the composer."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["new", "reply", "reply_all", "forward"] = "new"
    source_id: str | None = None
    draft_id: str | None = None
    to: list[EmailAddress] = Field(max_length=100)
    subject: Subject
    html: Html


class OutgoingEmail(BaseModel):
    """One personalised message to one person."""

    to: str
    to_name: str = ""
    subject: str
    html: str


class Submission(BaseModel):
    """What the mail service says about an email that was handed over."""

    state: Literal["sent", "not_sent", "unknown"]
    sent_at: datetime | None = None
