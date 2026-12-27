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
