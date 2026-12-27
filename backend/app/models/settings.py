from typing import Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ContactField = Literal["name", "email", "phone", "linkedin", "stack", "location", "status"]
CONTACT_FIELDS: tuple[ContactField, ...] = ("name", "email", "phone", "linkedin", "stack", "location", "status")


class SheetSource(BaseModel):
    """Which rows of which worksheet to use."""

    model_config = ConfigDict(extra="forbid")

    spreadsheet_id: str = Field(pattern=r"^[A-Za-z0-9_-]{2,200}$")
    sheet_id: int = Field(ge=0)
    header_row: int = Field(default=1, ge=1)
    start_row: int = Field(default=2, ge=1)
    end_row: int | None = Field(default=None, ge=1)
    count: int | None = Field(default=None, ge=1)
    mapping: dict[ContactField, int | None] = {}

    @model_validator(mode="after")
    def check_range(self) -> "SheetSource":
        if self.start_row <= self.header_row:
            raise ValueError(f"The start row must be below the header row ({self.header_row}).")
        if self.end_row is not None and self.end_row < self.start_row:
            raise ValueError("The end row can't be above the start row.")
        if self.end_row is not None and self.count is not None and self.end_row - self.start_row + 1 != self.count:
            rows = self.end_row - self.start_row + 1
            raise ValueError(
                f"Rows {self.start_row} to {self.end_row} are {rows} rows, but the count is {self.count}. "
                "Change one of them, or leave one empty."
            )
        return self

    @property
    def last_row(self) -> int | None:
        """The last row to read, or None for "to the end of the sheet"."""
        if self.end_row is not None:
            return self.end_row
        return self.start_row + self.count - 1 if self.count is not None else None


class AppSettings(BaseModel):
    version: str
    interval_seconds: int
    daily_limit: int
    timezone: str
    system_timezone: str
    microsoft_client_id: str
    microsoft_tenant: str
    google_client_id: str
    google_client_secret_set: bool
    last_source: SheetSource | None


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interval_seconds: int | None = Field(default=None, ge=2, le=3600)
    daily_limit: int | None = Field(default=None, ge=1, le=10_000)
    timezone: str | None = None
    microsoft_client_id: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9-]*$")
    microsoft_tenant: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9.-]+$")
    google_client_id: str | None = Field(default=None, max_length=300, pattern=r"^[A-Za-z0-9._-]*$")
    google_client_secret: str | None = Field(default=None, max_length=300)
    last_source: SheetSource | None = None

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str | None) -> str | None:
        if value is not None and value != "system" and value not in available_timezones():
            raise ValueError("That timezone isn't recognised.")
        return value
