"""Configuration, storage, secrets, access control and settings."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.database.db import Database
from app.main import create_app
from app.security.secrets import SecretStore
from app.utils import clock
from app.utils.lock import AlreadyRunning


def test_health_is_public(client):
    response = client.get("/api/health", headers={"X-BMM-Token": ""})
    assert response.json() == {"status": "ok", "version": "0.1.0"}


@pytest.mark.parametrize("token", ["", "wrong"])
def test_api_needs_the_token(client, token):
    assert client.get("/api/settings", headers={"X-BMM-Token": token}).status_code == 401


def test_other_websites_are_refused_even_with_the_token(client):
    assert client.get("/api/settings", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/settings", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/settings", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200


def test_backend_refuses_to_start_without_a_token():
    with pytest.raises(SystemExit, match="BMM_API_TOKEN"):
        Config.from_env({})
    with pytest.raises(SystemExit, match="32 characters"):
        Config.from_env({"BMM_API_TOKEN": "short", "BMM_HOST": "0.0.0.0"})


def test_example_values_count_as_unset():
    config = Config.from_env({"BMM_API_TOKEN": "x", "BMM_GOOGLE_CLIENT_ID": "your-google-client-id.apps.googleusercontent.com"})
    assert config.google_client_id == ""


def test_secrets_do_not_appear_in_config_repr():
    config = Config.from_env({"BMM_API_TOKEN": "tok-secret", "BMM_GOOGLE_CLIENT_SECRET": "goog-secret"})
    assert "tok-secret" not in repr(config) and "goog-secret" not in repr(config)


def test_settings_are_saved_across_restarts(config):
    headers = {"X-BMM-Token": config.api_token}
    with TestClient(create_app(config), headers=headers) as client:
        update = {"interval_seconds": 45, "daily_limit": 80, "timezone": "Europe/Warsaw"}
        assert client.put("/api/settings", json=update).status_code == 200
    with TestClient(create_app(config), headers=headers) as client:
        saved = client.get("/api/settings").json()
        assert {key: saved[key] for key in update} == update


@pytest.mark.parametrize(
    "update", [{"interval_seconds": 0}, {"daily_limit": -1}, {"timezone": "Mars/Base"}, {"unknown": 1}]
)
def test_invalid_settings_are_refused(client, update):
    response = client.put("/api/settings", json=update)
    assert response.status_code == 422
    assert response.json()["error"]["message"]


def test_google_secret_is_write_only(client, memory_keyring):
    response = client.put("/api/settings", json={"google_client_secret": "very-secret"})
    assert response.json()["google_client_secret_set"] is True
    assert "very-secret" not in response.text
    assert "very-secret" in memory_keyring.values.values()


def test_tokens_are_encrypted_on_disk(tmp_path):
    db = Database(tmp_path / "t.db")
    store = SecretStore(db, "bmm-tests")
    store.set_token("microsoft", "refresh-token-value")
    assert store.get_token("microsoft") == "refresh-token-value"
    assert b"refresh-token-value" not in db.one("SELECT value FROM secrets")["value"]
    db.close()
    assert b"refresh-token-value" not in b"".join(f.read_bytes() for f in tmp_path.iterdir())


def test_a_reset_keychain_means_signing_in_again(tmp_path, memory_keyring):
    db = Database(tmp_path / "t.db")
    store = SecretStore(db, "bmm-tests")
    store.set_token("microsoft", "value")
    memory_keyring.values.clear()
    assert store.get_token("microsoft") is None
    db.close()


def test_only_one_backend_per_data_folder(config):
    with TestClient(create_app(config)):
        with pytest.raises(AlreadyRunning):
            create_app(config)
    with TestClient(create_app(config)):
        pass  # The lock is released on shutdown.


def test_start_of_day_uses_the_chosen_timezone():
    moment = datetime(2026, 12, 26, 23, 30, tzinfo=UTC)  # 00:30 on the 27th in Warsaw
    assert clock.start_of_day("Europe/Warsaw", moment).astimezone(UTC) == datetime(2026, 12, 26, 23, 0, tzinfo=UTC)
