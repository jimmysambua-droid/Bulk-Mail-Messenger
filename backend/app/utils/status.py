"""Reading and writing the sheet's Status cell without losing what people typed there."""

import re
from datetime import datetime

from ..models.sheets import StatusKind
from . import clock

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+{_MONTH},?\s+\d{{4}}|\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}[./]\d{{1,2}}[./]\d{{2,4}})"
_TIME = r"(?:[\sT,]+(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?)?"
_STAMP = re.compile(rf"\b(?:email\s+)?sent(?:\s+on)?:?\s+{_DATE}{_TIME}", re.IGNORECASE)
_ONLY_DATE = re.compile(rf"^{_DATE}{_TIME}$", re.IGNORECASE)
_SENT_WORDS = {"sent", "email sent", "emailed", "contacted"}
_NOT_CONTACTED = {"not contacted", "not yet contacted", "not sent", "to contact", "pending", "new", "-", "n/a"}
_OPTED_OUT = re.compile(
    r"\b(unsubscribed?|opt(ed)?[\s-]?out|do[\s-]not[\s-](contact|e-?mail)|don['’]t (contact|e-?mail)|dnc|remove me|no (more )?e-?mails)\b",
    re.IGNORECASE,
)


def classify(text: str) -> StatusKind:
    """Only a real sending record counts as sent. Any other text is a person's note."""
    text = " ".join(text.split())
    lowered = text.lower().rstrip(".")
    if not text:
        return "empty"
    if _OPTED_OUT.search(text):
        return "opted_out"
    if lowered in _NOT_CONTACTED:
        return "not_contacted"
    if lowered in _SENT_WORDS or _STAMP.search(text) or _ONLY_DATE.match(text):
        return "sent"
    return "note"


def sent_text(moment: datetime, timezone: str) -> str:
    local = clock.in_timezone(moment, timezone)
    # Month and AM/PM names are spelled out here because strftime follows the system language.
    month = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[local.month - 1]
    half = "AM" if local.hour < 12 else "PM"
    return f"Email sent {month} {local.day:02d}, {local.year} {(local.hour % 12) or 12:02d}:{local.minute:02d} {half}"


def with_sent(current: str, sent: str) -> str:
    """The new cell text: replaces an old sending record or placeholder, and keeps any note."""
    kind = classify(current)
    if _STAMP.search(current):
        return _STAMP.sub(lambda _: sent, current, count=1)
    if kind in ("note", "opted_out"):
        return f"{current.rstrip()} | {sent}"
    return sent
