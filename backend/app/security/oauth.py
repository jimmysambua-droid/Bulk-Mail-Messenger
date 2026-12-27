"""OAuth 2.0 authorization code flow with PKCE for installed apps. Used for Microsoft and Google."""

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx

from ..models.mail import SignInState
from ..utils.errors import AppError, NotConnected, ServiceError, Unreachable
from .loopback import LoopbackListener
from .secrets import SecretStore

logger = logging.getLogger("bmm.oauth")

NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


@dataclass(frozen=True)
class OAuthApp:
    """A provider's endpoints together with this app's registration there."""

    label: str
    auth_url: str
    token_url: str
    client_id: str
    scopes: tuple[str, ...]
    # Must match the registered redirect; both providers ignore the port for loopback addresses.
    redirect_host: str
    client_secret: str = field(default="", repr=False)
    auth_params: tuple[tuple[str, str], ...] = ()


class OAuthClient:
    def __init__(self, name: str, app: Callable[[], OAuthApp], secrets_store: SecretStore, http: httpx.Client):
        self._name = name
        self._app = app
        self._secrets = secrets_store
        self._http = http
        self._refresh_lock = threading.Lock()
        self._listener: LoopbackListener | None = None
        self.sign_in = SignInState()

    @property
    def configured(self) -> bool:
        return bool(self._app().client_id)

    def start_sign_in(self, on_token: Callable[[str], Callable[[], None]], login_hint: str = "") -> str:
        """Returns the address to open in a browser.

        on_token gets the new access token, checks the account with it, and returns a
        function that saves the account. Nothing stored changes unless all of it works.
        """
        app = self._app()
        if not app.client_id:
            raise AppError(f"{app.label} sign-in isn't set up yet. Add the client ID first.", code="oauth_not_configured")
        self.cancel()
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(64)

        def finish(params: dict[str, str]) -> str | None:
            try:
                if "code" not in params:
                    raise AppError(_denied_message(app.label, params))
                tokens = self._request_token(
                    app,
                    grant_type="authorization_code",
                    code=params["code"],
                    redirect_uri=redirect_uri,
                    code_verifier=verifier,
                )
                if "refresh_token" not in tokens:
                    raise AppError(f"{app.label} didn't allow ongoing access. Try again and accept every permission.")
                save = on_token(tokens["access_token"])
                self._store(tokens, app)
                save()
            except AppError as error:
                self.sign_in = SignInState(state="failed", error=error.message)
                return error.message
            except Exception:
                logger.exception("%s sign-in failed", app.label)
                self.sign_in = SignInState(state="failed", error="Something went wrong while signing in. Try again.")
                return self.sign_in.error
            self.sign_in = SignInState()
            return None

        def expire() -> None:
            self.sign_in = SignInState(state="failed", error="Sign-in took too long. Try again.")

        self._listener = LoopbackListener(state, finish, expire)
        redirect_uri = f"http://{app.redirect_host}:{self._listener.port}"
        self.sign_in = SignInState(state="waiting")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = {
            "client_id": app.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(app.scopes),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            **dict(app.auth_params),
        }
        if login_hint:
            query["login_hint"] = login_hint
        return f"{app.auth_url}?{urlencode(query)}"

    def cancel(self) -> None:
        if self._listener:
            self._listener.close()
            self._listener = None
        self.sign_in = SignInState()

    def forget(self) -> None:
        self.cancel()
        self._secrets.delete_token(self._name)

    def access_token(self, *, rejected: str | None = None) -> str:
        """A usable access token, refreshed when it is about to expire or was just rejected."""
        with self._refresh_lock:
            app = self._app()
            stored = self._secrets.get_token(self._name)
            if not stored:
                raise NotConnected(f"Connect your {app.label} account first.")
            tokens = json.loads(stored)
            if tokens["expires_at"] - time.time() > 60 and tokens["access_token"] != rejected:
                return tokens["access_token"]
            if tokens["client_id"] != app.client_id:
                raise NotConnected(f"The {app.label} client ID has changed. Reconnect the account.", code="sign_in_expired")
            fresh = self._request_token(app, grant_type="refresh_token", refresh_token=tokens["refresh_token"])
            self._store({**tokens, **fresh}, app)
            return fresh["access_token"]

    def _store(self, tokens: dict, app: OAuthApp) -> None:
        kept = {
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "expires_at": time.time() + int(tokens.get("expires_in", 3600)),
            "client_id": app.client_id,
        }
        self._secrets.set_token(self._name, json.dumps(kept))

    def _request_token(self, app: OAuthApp, **grant: str) -> dict:
        data = {"client_id": app.client_id, **grant}
        if app.client_secret:
            data["client_secret"] = app.client_secret
        try:
            response = self._http.post(app.token_url, data=data)
        except httpx.TransportError as error:
            raise Unreachable(f"Can't reach {app.label}. Check your internet connection.") from error
        body = _json(response)
        if response.is_success and "access_token" in body:
            return body
        problem = str(body.get("error", ""))
        logger.warning("%s token request failed: %s %s", app.label, response.status_code, problem)
        if problem in ("invalid_grant", "interaction_required"):
            raise NotConnected(
                f"Your {app.label} sign-in has expired or was withdrawn. Reconnect the account.", code="sign_in_expired"
            )
        if problem in ("invalid_client", "unauthorized_client"):
            raise AppError(f"{app.label} didn't accept this app's client ID or secret. Check them in Settings.")
        if response.status_code >= 500 or response.status_code == 429:
            raise Unreachable(f"{app.label} sign-in is having trouble right now. Try again shortly.")
        raise ServiceError(f"{app.label} couldn't complete the sign-in. Try again.")


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _denied_message(label: str, params: dict[str, str]) -> str:
    if params.get("error") == "access_denied":
        return f"Access wasn't granted. {label} needs your permission before the app can continue."
    detail = params.get("error_description", "").splitlines()
    return f"{label} refused the sign-in. {detail[0][:300] if detail else ''}".strip()
