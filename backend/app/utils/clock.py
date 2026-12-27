"""Time helpers. Times are stored as UTC ISO strings and shown in the chosen timezone."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo


def now() -> datetime:
    return datetime.now(UTC)


def to_iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now_iso() -> str:
    return to_iso(now())


def parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text)


def in_timezone(moment: datetime, timezone: str) -> datetime:
    """Converts to the named zone, or to this computer's zone for "system"."""
    return moment.astimezone(None if timezone == "system" else ZoneInfo(timezone))


def start_of_day(timezone: str, moment: datetime | None = None) -> datetime:
    local = in_timezone(moment or now(), timezone)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    # Re-attach the zone so the offset is the one in force at midnight, not now.
    return midnight.astimezone() if timezone == "system" else midnight.replace(tzinfo=ZoneInfo(timezone))
