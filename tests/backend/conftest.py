import sys
from pathlib import Path

import keyring
import pytest
from fastapi.testclient import TestClient
from keyring.backend import KeyringBackend

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]

from app.config import Config  # noqa: E402
from app.main import create_app  # noqa: E402

TOKEN = "test-token-0123456789-0123456789-012345"


class MemoryKeyring(KeyringBackend):
    """Keeps test credentials out of the real system keychain."""

    priority = 1

    def __init__(self):
        super().__init__()
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[service, username] = password

    def delete_password(self, service, username):
        if self.values.pop((service, username), None) is None:
            raise keyring.errors.PasswordDeleteError


@pytest.fixture(autouse=True)
def memory_keyring():
    previous = keyring.get_keyring()
    store = MemoryKeyring()
    keyring.set_keyring(store)
    yield store
    keyring.set_keyring(previous)


@pytest.fixture
def config(tmp_path):
    return Config(api_token=TOKEN, data_dir=tmp_path / "data", keyring_service="bmm-tests")


@pytest.fixture
def client(config):
    with TestClient(create_app(config), headers={"X-BMM-Token": TOKEN}) as client:
        yield client


# Integration fixtures: the real services talk to the simulator over real HTTP.

import re  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from html import unescape  # noqa: E402

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from simulator.server import Simulator  # noqa: E402
from simulator.server import create_app as create_simulator  # noqa: E402


def wait_until(condition, timeout=10.0, message="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := condition():
            return result
        time.sleep(0.02)
    raise AssertionError(f"Timed out waiting for {message}")


@pytest.fixture
def sim():
    simulator = Simulator(extra_messages=60)
    server = uvicorn.Server(uvicorn.Config(create_simulator(simulator), host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_until(lambda: server.started, message="simulator")
    port = server.servers[0].sockets[0].getsockname()[1]
    simulator.url = f"http://127.0.0.1:{port}"
    yield simulator
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def cloud_config(sim, tmp_path):
    return Config(
        api_token=TOKEN,
        data_dir=tmp_path / "data",
        keyring_service="bmm-tests",
        microsoft_client_id="test-client",
        microsoft_login_url=f"{sim.url}/ms",
        graph_url=f"{sim.url}/graph/v1.0",
        google_client_id="test-client",
        google_client_secret="test-secret",
        google_auth_url=f"{sim.url}/google/auth",
        google_token_url=f"{sim.url}/google/token",
        google_userinfo_url=f"{sim.url}/google/userinfo",
        google_sheets_url=f"{sim.url}/sheets/v4/spreadsheets",
        google_drive_url=f"{sim.url}/drive/v3/files",
    )


def approve(auth_url, link="allow"):
    """Does what a person does in the browser: opens the sign-in page and follows a link."""
    page = httpx.get(auth_url).text
    href = unescape(re.search(rf'id="{link}" href="([^"]+)"', page)[1])
    return httpx.get(href).text


def connect_outlook(client):
    answer = client.post("/api/outlook/connect", json={"method": "oauth", "email": "alex.morgan@example.com"})
    assert answer.status_code == 200, answer.text
    return approve(answer.json()["auth_url"])


@pytest.fixture
def app_client(cloud_config):
    with TestClient(create_app(cloud_config), headers={"X-BMM-Token": TOKEN}) as client:
        connect_outlook(client)
        assert client.get("/api/outlook/status").json()["connected"]
        yield client
