"""Small HTML helpers for composing and quoting mail."""

import html
import re
from html.parser import HTMLParser

_BODY = re.compile(r"<body[^>]*>(.*?)(?:</body>|\Z)", re.IGNORECASE | re.DOTALL)
_BODY_OPEN = re.compile(r"<body[^>]*>", re.IGNORECASE)
_BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table", "ul", "ol"}
_HIDDEN = {"style", "script", "head", "title"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0
        self._link: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN:
            self._hidden += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in _BLOCKS:
            self.parts.append("\n")
        elif tag == "a":
            self._link = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in _HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in ("p", "ul", "ol", "table"):
            self.parts.append("\n")
        elif tag == "a" and self._link:
            text = self.parts[-1] if self.parts else ""
            if self._link.removeprefix("mailto:") not in text:
                self.parts.append(f" ({self._link})")
            self._link = None

    def handle_data(self, data):
        if not self._hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def to_text(markup: str) -> str:
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    lines = [line.strip() for line in "".join(parser.parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def from_text(text: str) -> str:
    return f'<div style="white-space:pre-wrap">{html.escape(text)}</div>'


def body_of(markup: str) -> str:
    match = _BODY.search(markup)
    return match.group(1) if match else markup


def prepend_to_body(document: str, fragment: str) -> str:
    match = _BODY_OPEN.search(document)
    return document[: match.end()] + fragment + document[match.end() :] if match else fragment + document


def email_document(fragment: str) -> str:
    """Wraps editor output with inline styles, because mail clients ignore stylesheets."""
    fragment = re.sub(r"<p>\s*</p>", "<p><br></p>", fragment)
    fragment = re.sub(r"<p(?=>| (?!style))", '<p style="margin:0 0 12px"', fragment)
    return f'<div style="font-family:\'Segoe UI\',Arial,sans-serif;font-size:11pt;color:#242424">{fragment}</div>'
