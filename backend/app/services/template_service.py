"""Email templates and {{placeholders}}."""

import html
import re
from collections.abc import Mapping

from pydantic import BaseModel

from ..database.db import Database
from ..utils import clock
from ..utils.html import email_document

# {{Name}} or {{Name|fallback text}}
_PLACEHOLDER = re.compile(r"\{\{([^{}|]*)(?:\|([^{}]*))?\}\}")

DEFAULT_SUBJECT = "Potential Opportunity"
DEFAULT_HTML = (
    "<p>Hello {{First Name|there}},</p>"
    "<p>I came across your profile and wanted to reach out regarding a potential opportunity.</p>"
    "<p>I noticed your experience with {{Stack}}.</p>"
    "<p>Would you be interested in discussing this opportunity?</p>"
    "<p>Best regards,<br>Your Name</p>"
)
EXAMPLE_CONTACT = {
    "Name": "Pablo Guimarães",
    "First Name": "Pablo",
    "Email": "pablo@example.com",
    "Phone": "+55 11 5550 0101",
    "LinkedIn": "linkedin.com/in/example",
    "Stack": "Python and FastAPI",
    "Location": "São Paulo",
}


class EmailTemplate(BaseModel):
    subject: str
    html: str
    updated_at: str | None = None


class RenderedEmail(BaseModel):
    subject: str
    html: str
    unknown: list[str]
    empty: list[str]


def normalize(name: str) -> str:
    """Matches {{linked in}} with a "LinkedIn" column."""
    return re.sub(r"[\W_]+", "", name).lower()


def _name(raw: str) -> str:
    # The editor may write spaces and symbols as HTML entities, or format part of the name.
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", raw)).split())


def placeholders(subject: str, markup: str) -> list[str]:
    names: dict[str, str] = {}
    for match in _PLACEHOLDER.finditer(f"{subject}\n{markup}"):
        names.setdefault(normalize(_name(match[1])), _name(match[1]))
    return list(names.values())


def render(subject: str, markup: str, values: Mapping[str, str]) -> RenderedEmail:
    """Fills in one contact's details. Values are inserted as text, never as HTML."""
    lookup: dict[str, str] = {}
    for name, value in values.items():
        lookup.setdefault(normalize(name), value.strip())
    unknown: dict[str, None] = {}
    empty: dict[str, None] = {}

    def fill(source: str, as_html: bool) -> str:
        def replace(match: re.Match) -> str:
            name = _name(match[1])
            value = lookup.get(normalize(name))
            if value is None:
                unknown[name] = None
                return match[0]
            if not value:
                if match[2] is not None:
                    return match[2].strip()
                empty[name] = None
            return html.escape(value).replace("\n", "<br>") if as_html else value

        return _PLACEHOLDER.sub(replace, source)

    # Line breaks in a subject would let a sheet cell add mail headers.
    filled_subject = " ".join(fill(subject, as_html=False).split())
    return RenderedEmail(
        subject=filled_subject,
        html=email_document(fill(markup, as_html=True)),
        unknown=list(unknown),
        empty=list(empty),
    )


class TemplateService:
    def __init__(self, db: Database):
        self._db = db

    def read(self) -> EmailTemplate:
        saved = self._db.get_setting("template")
        return EmailTemplate(**saved) if saved else EmailTemplate(subject=DEFAULT_SUBJECT, html=DEFAULT_HTML)

    def save(self, subject: str, markup: str) -> EmailTemplate:
        template = EmailTemplate(subject=subject, html=markup, updated_at=clock.now_iso())
        self._db.set_setting("template", template.model_dump())
        return template
