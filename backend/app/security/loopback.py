"""Receives an OAuth redirect on a temporary local port (RFC 8252)."""

import html
import socket
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Bulk Mail Messenger</title>
<body style="font:16px/1.5 'Segoe UI',system-ui,sans-serif;display:grid;place-content:center;height:90vh;text-align:center;color:#242424">
<h1 style="font-size:20px;margin:0 0 8px">{title}</h1><p style="margin:0;color:#616161;max-width:420px">{text}</p></body></html>"""


class _Server(HTTPServer):
    # On Windows, address reuse would let another program take over the port.
    allow_reuse_address = False
    timeout = 0.5


class _Server6(_Server):
    address_family = socket.AF_INET6


class LoopbackListener:
    """Waits for one redirect carrying the expected state, then closes."""

    def __init__(
        self,
        state: str,
        on_redirect: Callable[[dict[str, str]], str | None],
        on_timeout: Callable[[], None],
        lifetime: float = 600,
    ):
        """on_redirect returns an error message to show, or None when sign-in worked."""
        self._state = state
        self._on_redirect = on_redirect
        self._on_timeout = on_timeout
        self._deadline = time.monotonic() + lifetime
        self._finished = threading.Event()
        listener = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def do_GET(self) -> None:
                listener._handle(self)

            def log_message(self, *args) -> None:
                pass  # The request line holds the authorisation code.

        servers: list[HTTPServer] = [_Server(("127.0.0.1", 0), Handler)]
        self.port: int = servers[0].server_address[1]
        try:
            # "localhost" is looked up as ::1 first; without this, browsers wait before falling back.
            servers.append(_Server6(("::1", self.port), Handler))
        except OSError:
            pass  # No IPv6 here.
        for server in servers:
            threading.Thread(target=self._serve, args=(server,), name="oauth-redirect", daemon=True).start()

    def close(self) -> None:
        self._finished.set()

    def _serve(self, server: HTTPServer) -> None:
        with server:
            while not self._finished.is_set():
                if time.monotonic() > self._deadline:
                    self._finished.set()
                    self._on_timeout()
                    return
                server.handle_request()

    def _handle(self, request: BaseHTTPRequestHandler) -> None:
        params = {name: values[0] for name, values in parse_qs(urlsplit(request.path).query).items()}
        if params.get("state") != self._state:
            request.send_error(404)
            return
        self._finished.set()
        error = self._on_redirect(params)
        title = "Sign-in didn't work" if error else "You're connected"
        text = error or "You can close this tab and go back to Bulk Mail Messenger."
        page = _PAGE.format(title=html.escape(title), text=html.escape(text)).encode()
        request.send_response(200)
        request.send_header("Content-Type", "text/html; charset=utf-8")
        request.send_header("Content-Length", str(len(page)))
        request.end_headers()
        request.wfile.write(page)
