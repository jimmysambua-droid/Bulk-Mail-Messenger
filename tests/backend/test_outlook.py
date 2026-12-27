"""Sign-in and mail through Microsoft Graph, against the simulator."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import TOKEN, approve, connect_outlook


@pytest.fixture
def fresh_client(cloud_config):
    with TestClient(create_app(cloud_config), headers={"X-BMM-Token": TOKEN}) as client:
        yield client


def messages(client, folder="inbox", **params):
    response = client.get("/api/outlook/messages", params={"folder": folder, **params})
    assert response.status_code == 200, response.text
    return response.json()


def error(response):
    return response.json()["error"]


def test_sign_in_connects_and_survives_a_restart(cloud_config):
    headers = {"X-BMM-Token": TOKEN}
    with TestClient(create_app(cloud_config), headers=headers) as client:
        assert client.get("/api/outlook/status").json()["connected"] is False
        assert "connected" in connect_outlook(client)
    with TestClient(create_app(cloud_config), headers=headers) as client:
        status = client.get("/api/outlook/status").json()
        assert (status["connected"], status["method"], status["email"]) == (True, "oauth", "alex.morgan@example.com")
        assert messages(client)["items"]


def test_refusing_access_is_reported(fresh_client):
    url = fresh_client.post("/api/outlook/connect", json={"method": "oauth"}).json()["auth_url"]
    assert fresh_client.get("/api/outlook/status").json()["sign_in"]["state"] == "waiting"
    assert "granted" in approve(url, "deny")
    status = fresh_client.get("/api/outlook/status").json()
    assert status["connected"] is False
    assert status["sign_in"]["state"] == "failed"


def test_a_failed_reconnect_keeps_the_working_account(app_client):
    url = app_client.post("/api/outlook/connect", json={"method": "oauth"}).json()["auth_url"]
    approve(url, "deny")
    assert messages(app_client)["items"]


def test_mail_needs_a_connected_account(fresh_client):
    response = fresh_client.get("/api/outlook/messages")
    assert (response.status_code, error(response)["code"]) == (409, "not_connected")


def test_disconnect_forgets_the_tokens(app_client, cloud_config):
    assert app_client.post("/api/outlook/disconnect").json()["connected"] is False
    assert app_client.app.state.context.db.all("SELECT * FROM secrets") == []


def test_expired_access_token_is_refreshed(app_client, sim):
    sim.expire_tokens()
    assert messages(app_client)["items"]


def test_withdrawn_access_asks_to_reconnect(app_client, sim):
    sim.revoke()
    response = app_client.get("/api/outlook/messages")
    assert error(response)["code"] == "sign_in_expired"
    assert "Reconnect" in error(response)["message"]


def test_the_five_folders(app_client):
    folders = app_client.get("/api/outlook/folders").json()["items"]
    assert [folder["name"] for folder in folders] == ["Inbox", "Drafts", "Sent Items", "Deleted Items", "Junk Email"]
    # Two unread in Focused; the unread "Other" message isn't counted.
    assert folders[0]["unread"] == 3


def test_only_focused_mail_is_listed_and_found(app_client):
    page = messages(app_client)
    assert "Last chance: 40% off everything" not in [item["subject"] for item in page["items"]]
    assert messages(app_client, q="40% off")["items"] == []


@pytest.mark.parametrize("folder", ["drafts", "sent", "deleted", "junk"])
def test_every_folder_lists_its_messages(app_client, folder):
    assert len(messages(app_client, folder)["items"]) == 1


def test_paging_reaches_every_message_once(app_client):
    seen, cursor = [], None
    while True:
        page = messages(app_client, **({"cursor": cursor} if cursor else {}))
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 69


def test_a_cursor_cannot_send_the_token_elsewhere(app_client):
    response = app_client.get("/api/outlook/messages", params={"cursor": "https://evil.example/graph/v1.0/me/"})
    assert response.status_code == 400


@pytest.mark.parametrize("query", ["priya", "lucia.fernandez@example.com", "Contractor agreement", "net 30", 'quote " here'])
def test_search_by_sender_address_subject_and_text(app_client, query):
    items = messages(app_client, q=query)["items"]
    assert bool(items) == ("quote" not in query)


def test_reading_a_message(app_client):
    item = messages(app_client, q="Interview schedule")["items"][0]
    message = app_client.get(f"/api/outlook/messages/{item['id']}").json()
    assert message["sender"] == {"name": "Daniel Okafor", "email": "daniel.okafor@example.com"}
    assert message["to"][0]["email"] == "alex.morgan@example.com"
    assert "10:30" in message["html"]
    attachment = message["attachments"][0]
    assert attachment["name"] == "interview-schedule.pdf"
    file = app_client.get(f"/api/outlook/messages/{item['id']}/attachments/{attachment['id']}")
    assert file.content == b"Simulated contents of att0"
    assert file.headers["content-disposition"].startswith("attachment")
    assert file.headers["content-type"] == "application/octet-stream"


def test_mark_read_and_delete(app_client):
    item = messages(app_client)["items"][0]
    path = f"/api/outlook/messages/{item['id']}"
    app_client.patch(path, json={"is_read": True})
    assert messages(app_client)["items"][0]["is_read"] is True
    app_client.delete(path)
    assert item["id"] in [m["id"] for m in messages(app_client, "deleted")["items"]]
    app_client.delete(path, params={"permanent": True})
    assert app_client.get(path).status_code == 404


def test_reply_quotes_the_original_and_forward_keeps_attachments(app_client, sim):
    from app.models.mail import ComposePayload

    provider = app_client.app.state.context.outlook.provider()
    source = messages(app_client, q="Interview schedule")["items"][0]["id"]
    reply = ComposePayload(mode="reply", source_id=source, to=["daniel.okafor@example.com"], subject="Re: x", html="<p>Thanks!</p>")
    provider.send_message(reply)
    assert sim.deliveries[-1]["to"] == ["daniel.okafor@example.com"]
    assert sim.deliveries[-1]["html"].index("Thanks!") < sim.deliveries[-1]["html"].index("10:30")
    forward = ComposePayload(mode="forward", source_id=source, to=["mei.chen@example.com"], subject="Fw: x", html="<p>FYI</p>")
    draft = provider.save_draft(forward)
    assert sim.messages[draft]["attachments"][0]["name"] == "interview-schedule.pdf"


def test_passwords_never_reach_the_log_or_the_response(fresh_client, caplog):
    body = {"method": "app_password", "email": "not-an-address", "password": "hunter2-secret"}
    response = fresh_client.post("/api/outlook/connect", json=body)
    assert response.status_code == 400
    assert "hunter2-secret" not in response.text + caplog.text
