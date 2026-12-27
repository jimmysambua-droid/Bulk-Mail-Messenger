"""Pure rules: addresses, statuses, placeholders, ranges and column detection."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.models.settings import SheetSource
from app.services.sheets_service import column_letter, detect_columns, spreadsheet_id
from app.services.template_service import render
from app.utils import html, status
from app.utils.addresses import is_valid
from app.utils.errors import AppError


@pytest.mark.parametrize("address", ["pablo@example.com", "a.b+tag@mail.example.co.uk", "o'connor@example.ie", "x@bücher.de"])
def test_valid_addresses(address):
    assert is_valid(address)


@pytest.mark.parametrize(
    "address",
    ["", "plain", "a@b", "a b@example.com", "a@@example.com", ".a@example.com", "a..b@example.com", "a@-x.com", "a@x.com, b@x.com", "a@1.2.3.4", "a@example.com\nBcc: x@y.com"],
)
def test_invalid_addresses(address):
    assert not is_valid(address)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("", "empty"),
        ("Not Contacted", "not_contacted"),
        ("Email sent Dec 26, 2026 07:30 PM", "sent"),
        ("Sent on 2026-12-01", "sent"),
        ("Dec 3, 2026 4:20 PM", "sent"),
        ("03/12/2026", "sent"),
        ("Interested | Email sent Dec 26, 2026 07:30 PM", "sent"),
        ("Interested, call in January", "note"),
        ("Not interested", "note"),
        ("Will send portfolio on Dec 3, 2026", "note"),
        ("Asked if I sent the brief", "note"),
        ("No email address on LinkedIn", "note"),
        ("Unsubscribed", "opted_out"),
        ("Do not contact!", "opted_out"),
        ("asked to opt-out on Monday", "opted_out"),
    ],
)
def test_status_kinds(text, kind):
    assert status.classify(text) == kind


def test_sent_text_matches_the_agreed_format():
    moment = datetime(2026, 12, 26, 18, 30, tzinfo=UTC)
    assert status.sent_text(moment, "Europe/Warsaw") == "Email sent Dec 26, 2026 07:30 PM"
    assert status.sent_text(datetime(2026, 1, 5, 0, 5, tzinfo=UTC), "UTC") == "Email sent Jan 05, 2026 12:05 AM"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", "NEW"),
        ("Not Contacted", "NEW"),
        ("Email sent Dec 12, 2026 09:15 AM", "NEW"),
        ("Met at PyCon", "Met at PyCon | NEW"),
        ("Met at PyCon | Email sent Dec 12, 2026 09:15 AM", "Met at PyCon | NEW"),
        ("Dec 3, 2026 4:20 PM", "NEW"),
    ],
)
def test_notes_survive_a_status_update(before, after):
    assert status.with_sent(before, "NEW") == after


def test_a_repeated_update_does_not_pile_up():
    text = "Email sent Dec 26, 2026 07:30 PM"
    once = status.with_sent("Met at PyCon", text)
    assert status.with_sent(once, text) == once


def test_placeholders_are_filled():
    email = render("Role for {{ name }}", "<p>Hi {{Name}}, {{Linked In}}, {{Stack|your work}}</p>", {"Name": "Ana", "LinkedIn": "in/ana", "Stack": ""})
    assert email.subject == "Role for Ana"
    assert "Hi Ana, in/ana, your work" in email.html
    assert (email.unknown, email.empty) == ([], [])


def test_unknown_and_empty_placeholders_are_reported():
    email = render("{{Company}}", "<p>{{Stack}}</p>", {"Stack": " "})
    assert (email.unknown, email.empty) == (["Company"], ["Stack"])


def test_sheet_values_cannot_inject_html_headers_or_placeholders():
    email = render("Hi {{Name}}", "<p>{{Name}}</p>", {"Name": "<img src=x onerror=alert(1)>\r\nBcc: a@b.co {{Email}}", "Email": "secret"})
    assert "<img" not in email.html and "&lt;img" in email.html
    assert "\n" not in email.subject and "\r" not in email.subject
    assert "secret" not in email.html


def test_placeholder_written_with_formatting_or_entities():
    email = render("", "<p>{{<strong>Name</strong>}} {{Tech&nbsp;Stack}}</p>", {"Name": "Ana", "Tech Stack": "Go"})
    assert "Ana Go" in email.html


def test_plain_text_version():
    assert html.to_text('<p>Hi&nbsp;Ana,</p><ul><li>One</li><li>Two</li></ul><p><a href="https://x.co">Link</a></p>').split("\n") == [
        "Hi Ana,", "", "- One", "- Two", "", "Link (https://x.co)",
    ]


def source(**fields):
    return SheetSource(**{"spreadsheet_id": "abc", "sheet_id": 0, **fields})


def test_ranges():
    assert source(start_row=2, end_row=21, count=20).last_row == 21
    assert source(start_row=22, count=10).last_row == 31
    assert source().last_row is None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"start_row": 2, "end_row": 21, "count": 10}, "20 rows, but the count is 10"),
        ({"start_row": 5, "end_row": 4}, "above the start row"),
        ({"header_row": 3, "start_row": 3}, "below the header row"),
        ({"count": 0}, "greater than or equal to 1"),
    ],
)
def test_inconsistent_ranges_are_refused(fields, message):
    with pytest.raises(ValidationError, match=message):
        source(**fields)


def test_columns_are_found_by_header_in_any_order():
    mapping = detect_columns(["Status", "E-mail Address", "", "Full Name", "Skills"], {})
    assert mapping == {"name": 3, "email": 1, "phone": None, "linkedin": None, "stack": 4, "location": None, "status": 0}
    assert detect_columns(["A", "B"], {"email": 1})["email"] == 1
    with pytest.raises(AppError):
        detect_columns(["A"], {"email": 5})


def test_spreadsheet_links():
    assert spreadsheet_id("https://docs.google.com/spreadsheets/d/1AbC-d_9/edit#gid=0") == "1AbC-d_9"
    assert spreadsheet_id("https://docs.google.com/spreadsheets/u/1/d/1AbC/edit") == "1AbC"
    with pytest.raises(AppError):
        spreadsheet_id("https://example.com/sheet")
    assert [column_letter(i) for i in (0, 25, 26, 701, 702)] == ["A", "Z", "AA", "ZZ", "AAA"]
