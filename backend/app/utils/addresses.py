"""Email address checks and normalising."""

import re

# Deliberately stricter than the RFC: quoted local parts are almost always typos in a contact sheet.
_LOCAL = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*$")
_LABEL = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def is_valid(address: str) -> bool:
    local, at, domain = address.rpartition("@")
    if not at or len(local) > 64 or len(address) > 254 or not _LOCAL.match(local):
        return False
    try:
        labels = domain.encode("idna").decode().split(".")
    except UnicodeError:
        return False
    return len(labels) >= 2 and all(_LABEL.match(label) for label in labels) and not labels[-1].isdigit()


def key(address: str) -> str:
    """The form used to decide whether two addresses are the same person."""
    return address.strip().lower()
