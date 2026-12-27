"""Builds the services once and hands them to the API."""

import httpx

from .config import Config
from .database.db import Database
from .security.secrets import SecretStore
from .services.contacts_service import ContactsService
from .services.email_service import EmailService
from .services.outlook_service import OutlookService
from .services.sending_service import SendingService
from .services.settings_service import SettingsService
from .services.sheets_service import SheetsService
from .services.template_service import TemplateService
from .utils.lock import InstanceLock


class AppContext:
    def __init__(self, config: Config):
        config.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.lock = InstanceLock(config.data_dir)
        self.db = Database(config.data_dir / "bmm.db")
        self.secrets = SecretStore(self.db, config.keyring_service)
        self.settings = SettingsService(self.db, self.secrets, config)
        self.http = httpx.Client(timeout=httpx.Timeout(30, connect=10))
        self.outlook = OutlookService(config, self.db, self.secrets, self.settings, self.http)
        self.sheets = SheetsService(config, self.db, self.secrets, self.settings, self.http)
        self.contacts = ContactsService(self.db, self.sheets, self.settings)
        self.templates = TemplateService(self.db)
        self.emails = EmailService(self.outlook)
        self.sending = SendingService(self.db, self.outlook, self.sheets, self.contacts, self.settings)

    def start(self) -> None:
        """Called once the server is starting."""
        self.sending.start()

    def close(self) -> None:
        self.sending.close()
        self.sheets.close()
        self.outlook.close()
        self.http.close()
        self.db.close()
        self.lock.release()
