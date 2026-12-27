"""The connected Outlook account: signing in, signing out, and access to its mail."""

import logging
import threading

import httpx

from ..config import Config
from ..database.db import Database
from ..models.mail import Account, OutlookStatus
from ..security.oauth import OAuthApp, OAuthClient
from ..security.secrets import SecretStore
from ..utils.addresses import is_valid
from ..utils.errors import AppError, NotConnected
from .graph_provider import GraphProvider
from .imap_provider import ImapSmtpProvider, MailServers
from .mail_provider import MailProvider
from .settings_service import SettingsService

logger = logging.getLogger("bmm.outlook")

SCOPES = ("offline_access", "openid", "User.Read", "Mail.ReadWrite", "Mail.Send")
_PASSWORD = "outlook-app-password"


class OutlookService:
    def __init__(
        self, config: Config, db: Database, secrets: SecretStore, settings: SettingsService, http: httpx.Client
    ):
        self._config = config
        self._db = db
        self._secrets = secrets
        self._settings = settings
        self._http = http
        self._oauth = OAuthClient("microsoft", self._app, secrets, http)
        self._provider: MailProvider | None = None
        self._lock = threading.RLock()
        self.servers = MailServers(config.imap_host, config.smtp_host)

    def _app(self) -> OAuthApp:
        authority = f"{self._config.microsoft_login_url}/{self._settings.microsoft_tenant}/oauth2/v2.0"
        return OAuthApp(
            label="Microsoft",
            auth_url=f"{authority}/authorize",
            token_url=f"{authority}/token",
            client_id=self._settings.microsoft_client_id,
            scopes=SCOPES,
            redirect_host="localhost",
            auth_params=(("prompt", "select_account"),),
        )

    @property
    def account(self) -> Account | None:
        saved = self._db.get_setting("account")
        return Account(**saved) if saved else None

    def status(self) -> OutlookStatus:
        account = self.account
        return OutlookStatus(
            connected=account is not None,
            method=account.method if account else None,
            email=account.email if account else None,
            name=account.name if account else None,
            oauth_configured=self._oauth.configured,
            sign_in=self._oauth.sign_in,
        )

    def start_sign_in(self, email: str) -> str:
        def check(token: str):
            account = GraphProvider(self._config.graph_url, lambda **_: token, self._http).account()

            def save() -> None:
                self._secrets.delete_password(_PASSWORD)
                self._set_account(account)

            return save

        return self._oauth.start_sign_in(check, login_hint=email if is_valid(email) else "")

    def connect_with_password(self, email: str, password: str) -> None:
        email = email.strip()
        if not is_valid(email):
            raise AppError("Enter a valid email address.")
        if not password:
            raise AppError("Enter the app password.")
        account = Account(method="app_password", email=email, name=email)
        provider = ImapSmtpProvider(self.servers, account, password)
        try:
            provider.test_connection()
        finally:
            provider.close()
        self._secrets.set_password(_PASSWORD, password)
        self._oauth.forget()
        self._set_account(account)

    def disconnect(self) -> None:
        self._oauth.forget()
        self._secrets.delete_password(_PASSWORD)
        self._set_account(None)

    def provider(self) -> MailProvider:
        with self._lock:
            if self._provider is None:
                account = self.account
                if account is None:
                    raise NotConnected("Connect your Outlook account first.")
                if account.method == "oauth":
                    self._provider = GraphProvider(self._config.graph_url, self._oauth.access_token, self._http)
                else:
                    password = self._secrets.get_password(_PASSWORD)
                    if not password:
                        raise NotConnected("The saved app password is gone. Disconnect and connect the account again.")
                    self._provider = ImapSmtpProvider(self.servers, account, password)
            return self._provider

    def session(self) -> tuple[Account, MailProvider]:
        """The account and its provider together, so the two can't belong to different accounts."""
        with self._lock:
            provider = self.provider()
            account = self.account
            assert account is not None
            return account, provider

    def close(self) -> None:
        self._oauth.cancel()
        with self._lock:
            if self._provider:
                self._provider.close()
                self._provider = None

    def _set_account(self, account: Account | None) -> None:
        with self._lock:
            if self._provider:
                self._provider.close()
                self._provider = None
            if account:
                self._db.set_setting("account", account.model_dump())
            else:
                self._db.delete_setting("account")
