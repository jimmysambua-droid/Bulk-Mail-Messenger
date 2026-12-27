"""Configuration read once from the environment at startup."""

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "BulkMailMessenger"
VERSION = "0.1.0"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def default_data_dir() -> Path:
    """The same folder for the web and desktop versions, so both share one sending history."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


@dataclass(frozen=True)
class Config:
    api_token: str = field(repr=False)
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8765
    allowed_origins: frozenset[str] = frozenset()
    static_dir: Path | None = None
    keyring_service: str = APP_NAME

    microsoft_client_id: str = ""
    microsoft_tenant: str = "common"
    microsoft_login_url: str = "https://login.microsoftonline.com"
    graph_url: str = "https://graph.microsoft.com/v1.0"

    google_client_id: str = ""
    google_client_secret: str = field(default="", repr=False)
    google_auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    google_userinfo_url: str = "https://openidconnect.googleapis.com/v1/userinfo"
    google_sheets_url: str = "https://sheets.googleapis.com/v4/spreadsheets"
    google_drive_url: str = "https://www.googleapis.com/drive/v3/files"

    imap_host: str = "outlook.office365.com"
    smtp_host: str = "smtp-mail.outlook.com"

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Config":
        token = env.get("BMM_API_TOKEN", "")
        host = env.get("BMM_HOST", "127.0.0.1")
        if not token:
            raise SystemExit("BMM_API_TOKEN is not set. Start the app with 'npm run dev', or set a long random token.")
        if host not in LOOPBACK_HOSTS and len(token) < 32:
            raise SystemExit("BMM_API_TOKEN must be at least 32 characters when the backend is reachable from a network.")

        # Values copied unchanged from .env.example count as unset.
        def text(name: str, default: str = "") -> str:
            value = env.get(name, "").strip()
            return default if not value or value.startswith("your-") else value

        static = env.get("BMM_STATIC_DIR")
        overrides = {
            name: text(f"BMM_{name.upper()}", getattr(cls, name))
            for name in (
                "microsoft_client_id",
                "microsoft_tenant",
                "microsoft_login_url",
                "graph_url",
                "google_client_id",
                "google_auth_url",
                "google_token_url",
                "google_userinfo_url",
                "google_sheets_url",
                "google_drive_url",
                "imap_host",
                "smtp_host",
                "keyring_service",
            )
        }
        return cls(
            api_token=token,
            data_dir=Path(env["BMM_DATA_DIR"]) if env.get("BMM_DATA_DIR") else default_data_dir(),
            host=host,
            port=int(env.get("BMM_PORT") or cls.port),
            allowed_origins=frozenset(o.strip() for o in env.get("BMM_ALLOWED_ORIGINS", "").split(",") if o.strip()),
            static_dir=Path(static) if static else None,
            google_client_secret=text("BMM_GOOGLE_CLIENT_SECRET"),
            **overrides,
        )
