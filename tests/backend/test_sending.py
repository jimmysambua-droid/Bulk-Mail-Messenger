"""The bulk sending engine, including crashes and dropped connections."""

import copy
import re
import time
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models.mail import OutgoingEmail
from app.services.sending_service import SendingService
from app.utils.clock import parse_iso
from conftest import TOKEN, approve, connect_outlook, wait_until

HEADERS = {"X-BMM-Token": TOKEN}
SOURCE = {"spreadsheet_id": "demo-sheet-1", "sheet_id": 0}
ELIGIBLE = {
    2: "pablo.guimaraes@example.com",
    3: "hannah.weiss@example.com",
    5: "sofia.rossi@example.com",
    10: "ethan.brooks@example.com",
    12: "liam.oconnor@example.com",
    13: "chloe.martin@example.com",
}
SENT = re.compile(r"^Email sent [A-Z][a-z]{2} \d\d, \d{4} \d\d:\d\d [AP]M$")
STATUS = 6


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(SendingService, "settle_delays", (0.01, 0.01, 0.01))
    monkeypatch.setattr(SendingService, "retry_delays", (0.05, 0.05))
    monkeypatch.setattr(SendingService, "sheet_retry_delays", (0.05, 0.05))


def set_interval(client, seconds):
    client.app.state.context.db.set_setting("interval_seconds", seconds)


@pytest.fixture
def client(app_client):
    approve(app_client.post("/api/sheets/connect").json()["auth_url"])
    set_interval(app_client, 0)
    return app_client


def start(client, rows=ELIGIBLE, request_id="request-0001", expect=202, **fields):
    body = {
        "request_id": request_id,
        "source": SOURCE,
        "subject": "Role for {{Name}}",
        "html": "<p>Hello {{Name}}, about {{Stack|your work}}</p>",
        "rows": rows if isinstance(rows, list) else [{"row": row, "email": email} for row, email in rows.items()],
        "confirmed": True,
        **fields,
    }
    response = client.post("/api/email/send", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def job(client, job_id):
    return client.get(f"/api/email/jobs/{job_id}").json()


def finished(client, job_id, status="completed"):
    def done():
        current = job(client, job_id)
        return current if current["status"] == status and not current["sheet_pending"] else None

    return wait_until(done, message=f"job to be {status}: {job(client, job_id)}")


def delivered(sim):
    return [delivery["to"][0] for delivery in sim.deliveries]


def assert_nobody_emailed_twice(sim):
    assert [address for address, count in Counter(delivered(sim)).items() if count > 1] == []


def test_each_contact_gets_one_personal_email_and_a_status(client, sim):
    before = copy.deepcopy(sim.spreadsheets)
    result = finished(client, start(client)["id"])
    assert (result["sent"], result["failed"], result["remaining"]) == (6, 0, 0)

    # One separate message per contact, in sheet order, never CC.
    assert [delivery["to"] for delivery in sim.deliveries] == [[email] for email in ELIGIBLE.values()]
    assert all(delivery["cc"] == [] for delivery in sim.deliveries)
    assert sim.deliveries[0]["subject"] == "Role for Pablo Guimarães"
    assert "Hello Pablo Guimarães, about Python, FastAPI" in sim.deliveries[0]["html"]
    assert "about your work" in sim.deliveries[2]["html"]

    # Only Status cells of emailed contacts changed, and the note was kept.
    assert SENT.match(sim.cell(2, STATUS))
    note, stamp = sim.cell(5, STATUS).split(" | ")
    assert note == "Met at PyCon, prefers email" and SENT.match(stamp)
    assert {write["row"] for write in sim.sheet_writes} == set(ELIGIBLE)
    assert {(write["column"], write["input"]) for write in sim.sheet_writes} == {(STATUS, "RAW")}
    for book in (before, sim.spreadsheets):
        for row in ELIGIBLE:
            book["demo-sheet-1"]["worksheets"][0]["rows"][row - 1][STATUS] = "*"
    assert sim.spreadsheets == before

    # The log has everything it should.
    item = result["items"][0]
    assert item["provider_message_id"] and item["sent_at"] and item["subject"] == "Role for Pablo Guimarães"
    # Sent Items has the copies.
    sent = client.get("/api/outlook/messages", params={"folder": "sent"}).json()["items"]
    assert sum(message["subject"].startswith("Role for") for message in sent) == 6
    assert client.get("/api/outlook/messages", params={"folder": "drafts"}).json()["items"][0]["subject"].startswith("Senior")


def test_each_contact_is_greeted_by_first_name_or_the_corrected_one(client, sim):
    rows = [
        {"row": 2, "email": ELIGIBLE[2]},
        {"row": 3, "email": ELIGIBLE[3], "first_name": " Hanni "},
        {"row": 5, "email": ELIGIBLE[5], "first_name": ""},
    ]
    result = start(client, subject="For {{First Name|you}}", html="<p>Hello {{First Name|there}},</p>", rows=rows)
    finished(client, result["id"])
    assert [delivery["subject"] for delivery in sim.deliveries] == ["For Pablo", "For Hanni", "For you"]
    for delivery, name in zip(sim.deliveries, ["Pablo", "Hanni", "there"], strict=True):
        assert f"Hello {name}," in delivery["html"]


def test_sending_needs_confirmation(client, sim):
    start(client, confirmed=False, expect=422)
    assert sim.deliveries == []


def test_the_same_request_twice_is_one_send(client, sim):
    first = start(client)
    assert start(client)["id"] == first["id"]
    finished(client, first["id"])
    assert start(client)["id"] == first["id"]
    assert len(sim.deliveries) == 6


def test_only_one_send_at_a_time(client):
    set_interval(client, 60)
    start(client, {2: ELIGIBLE[2], 3: ELIGIBLE[3]})
    assert "still open" in start(client, {10: ELIGIBLE[10]}, "request-0002", expect=409)["error"]["message"]


def test_contacts_already_emailed_are_skipped_unless_chosen(client, sim):
    finished(client, start(client, {2: ELIGIBLE[2]})["id"])
    sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"][1][STATUS] = ""  # Someone cleared the cell.
    assert "None of the chosen" in start(client, {2: ELIGIBLE[2]}, "request-0002", expect=400)["error"]["message"]
    rows = [{"row": 2, "email": ELIGIBLE[2], "resend": True}]
    body = {"request_id": "request-0003", "source": SOURCE, "subject": "Again", "html": "<p>x</p>", "rows": rows, "confirmed": True}
    finished(client, client.post("/api/email/send", json=body).json()["id"])
    assert delivered(sim) == [ELIGIBLE[2]] * 2


def test_unknown_placeholder_blocks_the_send(client, sim):
    assert "{{Company}}" in start(client, html="<p>{{Company}}</p>", expect=400)["error"]["message"]
    assert sim.deliveries == []


def test_a_refused_email_is_failed_and_never_marked_sent(client, sim):
    sim.fault("send", "reject")
    result = finished(client, start(client)["id"])
    assert (result["sent"], result["failed"]) == (5, 1)
    assert result["items"][0]["state"] == "failed" and result["items"][0]["error"]
    assert sim.cell(2, STATUS) == "Not Contacted"
    # Its draft isn't left behind.
    drafts = client.get("/api/outlook/messages", params={"folder": "drafts"}).json()["items"]
    assert len(drafts) == 1


@pytest.mark.parametrize("fault", ["drop_after", "error_after"])
def test_lost_answer_after_sending_is_reconciled_not_repeated(client, sim, fault):
    sim.fault("send", fault)
    result = finished(client, start(client)["id"])
    assert (result["sent"], result["uncertain"]) == (6, 0)
    assert_nobody_emailed_twice(sim)
    assert SENT.match(sim.cell(2, STATUS))


def test_request_lost_before_sending_is_retried_once(client, sim):
    sim.fault("send", "drop_before")
    result = finished(client, start(client)["id"])
    assert result["sent"] == 6
    assert_nobody_emailed_twice(sim)


def test_unconfirmable_email_waits_for_a_person(client, sim):
    sim.fault("send", "vanish_after")
    result = finished(client, start(client)["id"])
    assert (result["sent"], result["uncertain"]) == (5, 1)
    assert sim.cell(2, STATUS) == "Not Contacted"
    # It can't be queued again while in doubt.
    contacts = client.post("/api/sheets/preview", json=SOURCE).json()["contacts"]
    assert contacts[0]["eligibility"] == "unconfirmed"
    item = result["items"][0]
    client.post(f"/api/email/items/{item['id']}/resolve", json={"sent": True})
    assert finished(client, result["id"])["sent"] == 6
    assert SENT.match(sim.cell(2, STATUS))
    assert_nobody_emailed_twice(sim)


def test_rate_limit_is_waited_out(client, sim):
    sim.fault("send", "rate_limit")
    assert finished(client, start(client, {2: ELIGIBLE[2]})["id"])["sent"] == 1
    assert_nobody_emailed_twice(sim)


def test_provider_quota_pauses_and_resumes_without_loss(client, sim):
    sim.fault("send", "quota")
    paused = finished(client, start(client)["id"], "paused")
    assert (paused["pause_reason"], paused["sent"], paused["remaining"]) == ("account", 0, 6)
    client.post(f"/api/email/jobs/{paused['id']}/resume")
    assert finished(client, paused["id"])["sent"] == 6
    assert_nobody_emailed_twice(sim)


def test_withdrawn_sign_in_pauses_until_reconnected(client, sim):
    set_interval(client, 0.2)
    started = start(client)
    wait_until(lambda: len(sim.deliveries) >= 2)
    sim.revoke()
    paused = wait_until(lambda: (j := job(client, started["id"]))["status"] == "paused" and j)
    assert paused["pause_reason"] == "account" and "Reconnect" in paused["message"]
    connect_outlook(client)
    approve(client.post("/api/sheets/connect").json()["auth_url"])
    client.post(f"/api/email/jobs/{started['id']}/resume")
    client.post(f"/api/email/jobs/{started['id']}/retry-sheet")
    assert finished(client, started["id"])["sent"] == 6
    assert_nobody_emailed_twice(sim)


def test_repeated_failures_pause_the_job(client, sim):
    sim.fault("send", *["reject"] * 5)
    paused = finished(client, start(client)["id"], "paused")
    assert (paused["pause_reason"], paused["failed"], paused["remaining"]) == ("errors", 5, 1)


def test_pause_resume_and_stop(client, sim):
    set_interval(client, 0.3)
    started = start(client)
    wait_until(lambda: len(sim.deliveries) == 1)
    assert client.post(f"/api/email/jobs/{started['id']}/pause").json()["status"] == "paused"
    wait_until(lambda: job(client, started["id"])["items"][0]["state"] == "sent")
    count = len(sim.deliveries)
    time.sleep(0.6)
    assert len(sim.deliveries) == count
    client.post(f"/api/email/jobs/{started['id']}/resume")
    wait_until(lambda: len(sim.deliveries) == count + 1)
    stopped = client.post(f"/api/email/jobs/{started['id']}/stop").json()
    assert stopped["status"] == "stopped" and stopped["remaining"] <= 1
    time.sleep(0.6)
    final = finished(client, started["id"], "stopped")
    assert final["sent"] == len(sim.deliveries) and final["sent"] + final["cancelled"] == 6
    # Those left out can be loaded and sent later.
    set_interval(client, 0)
    rest = {row: email for row, email in ELIGIBLE.items() if email not in delivered(sim)}
    finished(client, start(client, rest, "request-0002")["id"])
    assert sorted(delivered(sim)) == sorted(ELIGIBLE.values())


def test_daily_limit_pauses(client, sim):
    client.put("/api/settings", json={"daily_limit": 2})
    paused = finished(client, start(client)["id"], "paused")
    assert (paused["pause_reason"], paused["sent"]) == ("daily_limit", 2)
    client.put("/api/settings", json={"daily_limit": 50})
    client.post(f"/api/email/jobs/{paused['id']}/resume")
    assert finished(client, paused["id"])["sent"] == 6


def test_interval_between_emails_is_kept(client, sim):
    set_interval(client, 0.4)
    result = finished(client, start(client, {2: ELIGIBLE[2], 3: ELIGIBLE[3], 5: ELIGIBLE[5]})["id"])
    attempts = [row["attempted_at"] for row in client.app.state.context.db.all("SELECT attempted_at FROM send_items ORDER BY id")]
    gaps = [(parse_iso(b) - parse_iso(a)).total_seconds() for a, b in zip(attempts, attempts[1:], strict=False)]
    assert result["sent"] == 3 and min(gaps) >= 0.4


def test_sheet_outage_is_retried_without_resending(client, sim):
    sim.fault("sheet_write", "unavailable", "drop")
    result = finished(client, start(client, {2: ELIGIBLE[2]})["id"])
    assert result["items"][0]["sheet_state"] == "updated"
    assert SENT.match(sim.cell(2, STATUS))
    assert delivered(sim) == [ELIGIBLE[2]]


def test_sheet_permission_problem_is_recorded_separately(client, sim):
    sim.fault("sheet_write", "forbidden")
    result = finished(client, start(client, {2: ELIGIBLE[2]})["id"])
    item = result["items"][0]
    assert (item["state"], item["sheet_state"]) == ("sent", "failed") and "permission" in item["sheet_error"]
    client.post(f"/api/email/jobs/{result['id']}/retry-sheet")
    assert finished(client, result["id"])["items"][0]["sheet_state"] == "updated"
    assert delivered(sim) == [ELIGIBLE[2]]


def test_status_follows_a_contact_whose_row_moved(client, sim):
    set_interval(client, 0.3)
    started = start(client, {2: ELIGIBLE[2], 13: ELIGIBLE[13]})
    wait_until(lambda: sim.sheet_writes)
    rows = sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"]
    rows.insert(1, ["Inserted", "new.person@example.com", "", "", "", "", "Keep me"])
    finished(client, started["id"])
    assert SENT.match(sim.cell(14, STATUS))  # Chloé moved from row 13 to 14.
    assert sim.cell(13, STATUS) == "" and sim.cell(2, STATUS) == "Keep me"


def test_status_is_not_written_when_the_contact_is_gone(client, sim):
    set_interval(client, 0.3)
    started = start(client, {2: ELIGIBLE[2], 13: ELIGIBLE[13]})
    wait_until(lambda: sim.sheet_writes)
    sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"][12][1] = "replacement@example.com"
    result = finished(client, started["id"])
    assert result["items"][1]["sheet_state"] == "failed" and "isn't in the sheet" in result["items"][1]["sheet_error"]
    assert sim.cell(13, STATUS) == "Not Contacted"


def test_opting_out_during_a_send_is_respected(client, sim):
    set_interval(client, 0.3)
    started = start(client)
    wait_until(lambda: sim.deliveries)
    client.put("/api/email/opt-outs", json={"email": ELIGIBLE[13], "opted_out": True})
    result = finished(client, started["id"])
    assert (result["sent"], result["cancelled"]) == (5, 1)
    assert ELIGIBLE[13] not in delivered(sim)


# Restarts


def restart(cloud_config):
    return TestClient(create_app(cloud_config), headers=HEADERS)


def signed_in(client):
    connect_outlook(client)
    approve(client.post("/api/sheets/connect").json()["auth_url"])


def test_closing_mid_send_keeps_everything_and_resumes(cloud_config, sim):
    with restart(cloud_config) as client:
        signed_in(client)
        set_interval(client, 0.3)
        job_id = start(client)["id"]
        wait_until(lambda: len(sim.deliveries) == 2)
    count = len(sim.deliveries)
    with restart(cloud_config) as client:
        paused = job(client, job_id)
        assert (paused["status"], paused["pause_reason"], paused["sent"]) == ("paused", "restart", count)
        assert len(sim.deliveries) == count  # Nothing is sent until someone resumes.
        set_interval(client, 0)
        client.post(f"/api/email/jobs/{job_id}/resume")
        assert finished(client, job_id)["sent"] == 6
    assert_nobody_emailed_twice(sim)


@pytest.mark.parametrize("was_sent", [True, False])
def test_crash_while_handing_over_an_email(cloud_config, sim, was_sent):
    """The process died after marking an email as being submitted, so only the mailbox knows the result."""
    with restart(cloud_config) as client:
        signed_in(client)
        set_interval(client, 60)
        job_id = start(client, {2: ELIGIBLE[2], 3: ELIGIBLE[3]})["id"]
        wait_until(lambda: len(sim.deliveries) == 1)
        client.post(f"/api/email/jobs/{job_id}/pause")
        context = client.app.state.context
        provider = context.outlook.provider()
        email = OutgoingEmail(to=ELIGIBLE[3], subject="Role for Hannah Weiss", html="<p>x</p>")
        draft = provider.prepare(email)
        if was_sent:
            provider.submit(draft, email)
        context.db.execute(
            "UPDATE send_items SET state = 'submitting', provider_message_id = ?, attempted_at = '2026-12-26T10:00:00.000Z'"
            " WHERE job_id = ? AND email_key = ?",
            (draft, job_id, ELIGIBLE[3]),
        )
    with restart(cloud_config) as client:
        assert job(client, job_id)["uncertain"] == 1
        set_interval(client, 0)
        client.post(f"/api/email/jobs/{job_id}/resume")
        assert finished(client, job_id)["sent"] == 2
    assert sorted(delivered(sim)) == sorted([ELIGIBLE[2], ELIGIBLE[3]])


def test_history_survives_and_protects_after_restart(cloud_config, sim):
    with restart(cloud_config) as client:
        signed_in(client)
        set_interval(client, 0)
        job_id = start(client)["id"]
        finished(client, job_id)
    for row in ELIGIBLE:
        sim.spreadsheets["demo-sheet-1"]["worksheets"][0]["rows"][row - 1][STATUS] = ""
    with restart(cloud_config) as client:
        assert client.get("/api/email/jobs").json()["items"][0]["sent"] == 6
        assert "None of the chosen" in start(client, request_id="request-0002", expect=400)["error"]["message"]
    assert len(sim.deliveries) == 6


# Single emails


def test_template_is_saved(client):
    assert "Hello {{First Name|there}}," in client.get("/api/email/template").json()["html"]
    saved = client.put("/api/email/template", json={"subject": "Hey {{Name}}", "html": "<p>New</p>"}).json()
    assert client.get("/api/email/template").json() == saved


def test_test_email_uses_example_details(client, sim):
    body = {"to": "alex.morgan@example.com", "subject": "Role for {{Name}}", "html": "<p>{{Stack}}</p>"}
    assert client.post("/api/email/test", json=body).status_code == 200
    assert sim.deliveries[0]["subject"] == "[Test] Role for Pablo Guimarães"


def test_single_message_with_placeholders_is_stopped(client, sim):
    body = {"to": ["a@example.com"], "subject": "Hi", "html": "<p>{{Name}}</p>"}
    assert "Google Sheets" in client.post("/api/email/message", json=body).json()["error"]["message"]
    assert client.post("/api/email/message", json={**body, "html": "<p>Hi</p>", "to": ["bad"]}).status_code == 422
    assert client.post("/api/email/message", json={**body, "html": "<p>Hi</p>"}).status_code == 200
    assert delivered(sim) == ["a@example.com"]
