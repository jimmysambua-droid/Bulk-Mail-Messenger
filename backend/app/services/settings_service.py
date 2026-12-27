from datetime import datetime

from ..config import VERSION, Config
from ..database.db import Database
from ..models.settings import AppSettings, SettingsUpdate
from ..security.secrets import SecretStore

DEFAULTS = {"interval_seconds": 30, "daily_limit": 200, "timezone": "system", "last_source": None}
_GOOGLE_SECRET = "google-client-secret"


class SettingsService:
    """User settings. Sign-in IDs fall back to the environment, so .env and the UI both work."""

    def __init__(self, db: Database, secrets: SecretStore, config: Config):
        self._db = db
        self._secrets = secrets
        self._config = config

    def _value(self, key: str):
        return self._db.get_setting(key, DEFAULTS[key])

    @property
    def interval_seconds(self) -> int:
        return self._value("interval_seconds")

    @property
    def daily_limit(self) -> int:
        return self._value("daily_limit")

    @property
    def timezone(self) -> str:
        return self._value("timezone")

    @property
    def microsoft_client_id(self) -> str:
        return self._db.get_setting("microsoft_client_id") or self._config.microsoft_client_id

    @property
    def microsoft_tenant(self) -> str:
        return self._db.get_setting("microsoft_tenant") or self._config.microsoft_tenant

    @property
    def google_client_id(self) -> str:
        return self._db.get_setting("google_client_id") or self._config.google_client_id

    @property
    def google_client_secret(self) -> str:
        return self._secrets.get_password(_GOOGLE_SECRET) or self._config.google_client_secret

    def read(self) -> AppSettings:
        return AppSettings(
            version=VERSION,
            interval_seconds=self.interval_seconds,
            daily_limit=self.daily_limit,
            timezone=self.timezone,
            system_timezone=datetime.now().astimezone().tzname() or "local time",
            microsoft_client_id=self.microsoft_client_id,
            microsoft_tenant=self.microsoft_tenant,
            google_client_id=self.google_client_id,
            google_client_secret_set=bool(self.google_client_secret),
            last_source=self._value("last_source"),
        )

    def update(self, update: SettingsUpdate) -> AppSettings:
        values = update.model_dump(exclude_unset=True, exclude_none=True)
        secret = values.pop("google_client_secret", None)
        if secret:
            self._secrets.set_password(_GOOGLE_SECRET, secret)
        with self._db.transaction():
            for key, value in values.items():
                self._db.set_setting(key, value)
        return self.read()
