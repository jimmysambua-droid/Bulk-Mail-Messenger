"""Builds the services once and hands them to the API."""

from .config import Config
from .database.db import Database
from .security.secrets import SecretStore
from .services.settings_service import SettingsService
from .utils.lock import InstanceLock


class AppContext:
    def __init__(self, config: Config):
        config.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.lock = InstanceLock(config.data_dir)
        self.db = Database(config.data_dir / "bmm.db")
        self.secrets = SecretStore(self.db, config.keyring_service)
        self.settings = SettingsService(self.db, self.secrets, config)

    def start(self) -> None:
        """Called once the server is starting."""

    def close(self) -> None:
        self.db.close()
        self.lock.release()
