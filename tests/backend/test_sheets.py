"""Google sign-in, reading contacts and deciding who can be emailed."""

import pytest

from conftest import approve

SOURCE = {"spreadsheet_id": "demo-sheet-1", "sheet_id": 0}


@pytest.fixture
def client(app_client):
    approve(app_client.post("/api/sheets/connect").json()["auth_url"])
    assert app_client.get("/api/sheets/status").json()["connected"]
    return app_client


def preview(client, **fields):
    response = client.post("/api/sheets/preview", json={**SOURCE, **fields})
    assert response.status_code == 200, response.text
    return response.json()


def error(response):
    return response.json()["error"]["message"]


def test_sheets_need_a_google_account(app_client):
    response = app_client.post("/api/sheets/preview", json=SOURCE)
    assert response.status_code == 409 and "Google" in error(response)


def test_listing_and_opening_by_link(client):
    assert client.get("/api/sheets/spreadsheets").json()["items"][0]["name"] == "Engineering candidates"
    link = "https://docs.google.com/spreadsheets/d/demo-sheet-1/edit#gid=0"
    book = client.get("/api/sheets/worksheets", params={"spreadsheet": link}).json()
    assert [sheet["title"] for sheet in book["worksheets"]] == ["Candidates", "Designers"]
    missing = client.get("/api/sheets/worksheets", params={"spreadsheet": "no-such-sheet"})
    assert missing.status_code == 404 and "Check the link" in error(missing)


def test_every_contact_gets_the_right_verdict(client):
    data = preview(client)
    assert (data["start_row"], data["end_row"], len(data["contacts"])) == (2, 13, 12)
    assert {contact["row"]: contact["eligibility"] for contact in data["contacts"]} == {
        2: "eligible",
        3: "eligible",
        4: "already_sent",
        5: "eligible",  # A note, not a sending record.
        6: "missing_email",
        7: "invalid_email",
        8: "duplicate",  # Same address as row 2 in different letter case.
        9: "opted_out",
        10: "eligible",
        11: "already_sent",  # A bare timestamp.
        12: "eligible",
        13: "eligible",
    }
    assert data["contacts"][3]["status_kind"] == "note"


def test_ranges_select_rows(client):
    assert [contact["row"] for contact in preview(client, start_row=3, count=2)["contacts"]] == [3, 4]
    assert [contact["row"] for contact in preview(client, start_row=12, end_row=50)["contacts"]] == [12, 13]
    response = client.post("/api/sheets/preview", json={**SOURCE, "start_row": 2, "end_row": 5, "count": 9})
    assert response.status_code == 422 and "4 rows, but the count is 9" in error(response)
    assert "only 1000 rows" in error(client.post("/api/sheets/preview", json={**SOURCE, "start_row": 5000}))


def test_different_layout_header_row_and_manual_mapping(client):
    data = preview(client, sheet_id=1201, header_row=2, start_row=3)
    assert (data["mapping"]["name"], data["mapping"]["email"], data["mapping"]["status"]) == (0, 2, 5)
    assert data["contacts"][0]["values"]["Stack"] == "Figma, Motion"
    assert data["contacts"][0]["values"]["Notes"] == "Portfolio reviewed"
    remapped = preview(client, sheet_id=1201, header_row=2, start_row=3, mapping={"location": 1})
    assert remapped["contacts"][0]["values"]["Location"] == "Portfolio reviewed"


def test_empty_header_row_is_explained(client):
    response = client.post("/api/sheets/preview", json={**SOURCE, "header_row": 40, "start_row": 41})
    assert "Row 40 is empty" in error(response)


def test_no_permission_is_explained(client, sim):
    sim.fault("sheet_read", "forbidden")
    assert "permission" in error(client.post("/api/sheets/preview", json=SOURCE))


def test_validation_counts_and_placeholder_checks(client):
    rows = [{"row": 2, "email": "pablo.guimaraes@example.com"}, {"row": 4, "email": "omar.haddad@example.com"},
            {"row": 5, "email": "sofia.rossi@example.com"}]
    body = {"source": SOURCE, "subject": "Hi {{Company}}", "html": "<p>{{Stack}}</p>", "rows": rows}
    result = client.post("/api/sheets/validate", json=body).json()
    assert (result["eligible"], result["skipped"]) == (2, 1)
    assert result["unknown_placeholders"] == ["Company"]
    assert result["empty_placeholders"] == {"Stack": 1}


def test_first_names_come_from_the_full_name(client, sim):
    rows = sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"]
    rows[1][0] = "Juan Carlos Medina Ríos"
    contact = preview(client)["contacts"][0]
    assert (contact["first_name"], contact["values"]["First Name"]) == ("Juan Carlos", "Juan Carlos")
    assert contact["values"]["Name"] == "Juan Carlos Medina Ríos"


def test_the_sheets_own_first_name_column_wins(client, sim):
    rows = sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"]
    rows[0][2] = "first name"
    rows[1][2], rows[2][2] = "Pablito", ""
    first, second = preview(client)["contacts"][:2]
    assert (first["first_name"], first["values"]["first name"]) == ("Pablito", "Pablito")
    assert (second["first_name"], second["values"]["first name"]) == ("Hannah", "Hannah")


def test_a_sheet_that_changed_is_noticed(client):
    body = {"source": SOURCE, "subject": "Hi", "html": "<p>x</p>", "rows": [{"row": 2, "email": "someone.else@example.com"}]}
    response = client.post("/api/sheets/validate", json=body)
    assert response.status_code == 409 and "Load them again" in error(response)


def test_opting_out_and_back_in(client):
    address = {"email": "Hannah.Weiss@example.com"}
    client.put("/api/email/opt-outs", json={**address, "opted_out": True})
    assert preview(client)["contacts"][1]["eligibility"] == "opted_out"
    client.put("/api/email/opt-outs", json={**address, "opted_out": False})
    assert preview(client)["contacts"][1]["eligibility"] == "eligible"


def test_disconnecting_google(client):
    assert client.post("/api/sheets/disconnect").json()["connected"] is False
    assert client.post("/api/sheets/preview", json=SOURCE).status_code == 409
