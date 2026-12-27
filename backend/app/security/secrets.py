"""Credential storage.

Passwords live in the operating system's keychain (Windows Credential Manager,
macOS Keychain, Secret Service). OAuth tokens are too long for Credential Manager,
so they are encrypted in the local database with a key that lives in the keychain.
"""

import threading

import keyring
from cryptography.fernet import Fernet, InvalidToken
from keyring.errors import KeyringError, PasswordDeleteError

from ..database.db import Database
from ..utils.errors import AppError

_KEY_NAME = "token-encryption-key"


class KeychainUnavailable(AppError):
    status = 500
    code = "keychain_unavailable"

    def __init__(self) -> None:
        super().__init__(
            "The system's secure credential store isn't available, so credentials can't be saved safely."
        )


class SecretStore:
    def __init__(self, db: Database, service: str):
        self._db = db
        self._service = service
        self._lock = threading.Lock()

    def get_password(self, name: str) -> str | None:
        try:
            return keyring.get_password(self._service, name)
        except KeyringError as error:
            raise KeychainUnavailable from error

    def set_password(self, name: str, value: str) -> None:
        try:
            keyring.set_password(self._service, name, value)
        except KeyringError as error:
            raise KeychainUnavailable from error

    def delete_password(self, name: str) -> None:
        try:
            keyring.delete_password(self._service, name)
        except PasswordDeleteError:
            pass  # It wasn't there.
        except KeyringError as error:
            raise KeychainUnavailable from error

    def get_token(self, name: str) -> str | None:
        row = self._db.one("SELECT value FROM secrets WHERE name = ?", (name,))
        if not row:
            return None
        try:
            return self._cipher().decrypt(row["value"]).decode()
        except InvalidToken:
            # The keychain entry was reset. The token is unreadable, so sign-in is needed again.
            self.delete_token(name)
            return None

    def set_token(self, name: str, value: str) -> None:
        self._db.execute(
            "INSERT INTO secrets (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value",
            (name, self._cipher().encrypt(value.encode())),
        )

    def delete_token(self, name: str) -> None:
        self._db.execute("DELETE FROM secrets WHERE name = ?", (name,))

    def _cipher(self) -> Fernet:
        with self._lock:
            key = self.get_password(_KEY_NAME)
            if key is None:
                key = Fernet.generate_key().decode()
                self.set_password(_KEY_NAME, key)
            return Fernet(key)
