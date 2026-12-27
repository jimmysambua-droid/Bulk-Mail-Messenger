"""A local stand-in for Microsoft Graph, Google Sheets, Google Drive and both sign-ins.

It speaks the same HTTP as the real services and enforces the rules the app depends on:
PKCE, token expiry, Graph's filter and search limits, immutable IDs, and a draft being
sendable only once. Tests can queue faults; "npm run dev:demo" runs the app against it.
"""

import base64
import hashlib
import html
import itertools
import json
import os
import re
import secrets
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "mock"


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Dropped(Response):
    """Closes the connection in the middle of the answer."""

    async def __call__(self, scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"100")]})
        await send({"type": "http.response.body", "body": b"", "more_body": False})


class Simulator:
    def __init__(self, extra_messages: int = 0):
        mailbox = json.loads((FIXTURES / "mailbox.json").read_text("utf-8"))
        contacts = json.loads((FIXTURES / "contacts.json").read_text("utf-8"))
        self.account = mailbox["account"]
        self.lock = threading.RLock()
        self.counter = itertools.count(1)
        self.codes: dict[str, dict] = {}
        self.access: dict[str, str] = {}
        self.refresh: dict[str, str] = {}
        self.messages: dict[str, dict] = {}
        self.deliveries: list[dict] = []
        self.sheet_writes: list[dict] = []
        self.requests: list[tuple[str, str]] = []
        # Queued faults by operation: "draft", "send", "sheet_read", "sheet_write".
        self.faults: dict[str, list[str]] = {}
        self.spreadsheets = {
            "demo-sheet-1": {"title": contacts["title"], "worksheets": {w["id"]: w for w in contacts["worksheets"]}}
        }
        now = datetime.now(UTC)
        for item in mailbox["messages"]:
            self._seed(item, now - timedelta(minutes=item["minutes_ago"]))
        for index in range(extra_messages):
            self._seed(
                {
                    "folder": "inbox",
                    "from": [f"Sender {index}", f"sender{index}@example.com"],
                    "subject": f"Older message {index}",
                    "html": f"<p>Body of older message {index}.</p>",
                    "unread": False,
                },
                now - timedelta(days=20, minutes=index),
            )

    def _seed(self, item: dict, date: datetime) -> None:
        me = [self.account["name"], self.account["email"]]
        attachments = [
            {"id": f"att{n}", "name": name, "contentType": kind, "size": size, "isInline": False}
            for n, (name, kind, size) in enumerate(item.get("attachments", []))
        ]
        self.add_message(
            item["folder"],
            sender=item["from"],
            to=item.get("to", [me]),
            cc=item.get("cc", []),
            subject=item["subject"],
            content=item["html"],
            date=date,
            read=not item.get("unread"),
            draft=item.get("draft", False),
            focused=item.get("classification") != "other",
            attachments=attachments,
        )

    def add_message(
        self, folder, sender, to, subject, content, date=None, cc=(), read=True, draft=False, focused=True, attachments=()
    ) -> dict:
        def person(entry):
            return {"emailAddress": {"name": entry[0], "address": entry[1]}}

        identifier = f"AAkALg{next(self.counter):06d}-_="
        stamp = iso(date or datetime.now(UTC))
        self.messages[identifier] = {
            "id": identifier,
            "folder": folder,
            "subject": subject,
            "from": person(sender),
            "toRecipients": [person(entry) for entry in to],
            "ccRecipients": [person(entry) for entry in cc],
            "body": {"contentType": "html", "content": content},
            "receivedDateTime": stamp,
            "sentDateTime": stamp,
            "isRead": read,
            "isDraft": draft,
            "inferenceClassification": "focused" if focused else "other",
            "attachments": list(attachments),
        }
        return self.messages[identifier]

    def fault(self, operation: str, *kinds: str) -> None:
        self.faults.setdefault(operation, []).extend(kinds)

    def next_fault(self, operation: str) -> str | None:
        queue = self.faults.get(operation)
        return queue.pop(0) if queue else None

    def expire_tokens(self) -> None:
        self.access.clear()

    def revoke(self) -> None:
        self.access.clear()
        self.refresh.clear()

    def cell(self, row: int, column: int, sheet: int = 0, book: str = "demo-sheet-1") -> str:
        rows = self.spreadsheets[book]["worksheets"][sheet]["rows"]
        cells = rows[row - 1]
        return cells[column] if column < len(cells) else ""


def create_app(sim: Simulator) -> FastAPI:
    app = FastAPI()

    def graph_error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)

    @app.middleware("http")
    async def authorise(request: Request, call_next):
        path = request.url.path
        sim.requests.append((request.method, path))
        provider = "ms" if path.startswith("/graph") else "google" if path.startswith(("/sheets", "/drive", "/google/userinfo")) else None
        if provider:
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            if sim.access.get(token) != provider:
                return graph_error(401, "InvalidAuthenticationToken", "Access token has expired or is invalid.")
        return await call_next(request)

    @app.get("/sim/health")
    def health():
        return {"ok": True}

    @app.get("/sim/state")
    def state():
        return {"deliveries": sim.deliveries, "tokens": [*sim.access, *sim.refresh]}

    @app.post("/sim/fault/{op}/{kind}")
    def fault(op: str, kind: str):
        """Makes the next call fail, for trying out problems by hand in the demo."""
        sim.fault(op, kind)
        return {"ok": True}

    # Sign-in

    def consent(provider: str, request: Request) -> HTMLResponse:
        query = request.query_params
        assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(12)
        sim.codes[code] = {"provider": provider, "challenge": query["code_challenge"], "redirect": query["redirect_uri"]}
        allow = html.escape(f"{query['redirect_uri']}?{urlencode({'code': code, 'state': query['state']})}")
        deny = html.escape(f"{query['redirect_uri']}?{urlencode({'error': 'access_denied', 'state': query['state']})}")
        return HTMLResponse(
            f"""<!doctype html><meta charset="utf-8"><title>Local simulator</title>
            <body style="font:16px system-ui;max-width:420px;margin:15vh auto">
            <h1 style="font-size:20px">Local simulator</h1>
            <p>This is the demo sign-in on your own computer. No real account is used.</p>
            <p><a id="allow" href="{allow}">Continue as {html.escape(sim.account["email"])}</a></p>
            <p><a id="deny" href="{deny}">Refuse access</a></p>"""
        )

    @app.get("/ms/{tenant}/oauth2/v2.0/authorize")
    def ms_authorize(tenant: str, request: Request):
        return consent("ms", request)

    @app.get("/google/auth")
    def google_authorize(request: Request):
        return consent("google", request)

    async def token(provider: str, request: Request) -> JSONResponse:
        form = await request.form()
        if form["grant_type"] == "authorization_code":
            grant = sim.codes.pop(form["code"], None)
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if not grant or grant["challenge"] != challenge or grant["redirect"] != form["redirect_uri"]:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
        elif sim.refresh.get(form["refresh_token"]) != provider:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        access, refresh = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
        sim.access[access] = provider
        sim.refresh[refresh] = provider
        return JSONResponse({"access_token": access, "refresh_token": refresh, "expires_in": 3600})

    @app.post("/ms/{tenant}/oauth2/v2.0/token")
    async def ms_token(tenant: str, request: Request):
        return await token("ms", request)

    @app.post("/google/token")
    async def google_token(request: Request):
        return await token("google", request)

    # Microsoft Graph

    names = {"inbox": "inbox", "drafts": "drafts", "sentitems": "sent", "deleteditems": "deleted", "junkemail": "junk"}

    def find(identifier: str) -> dict | None:
        base, _, folder = identifier.partition("~")
        message = sim.messages.get(base)
        return message if message and (not folder or message["folder"] == folder) else None

    def view(message: dict, request: Request) -> dict:
        immutable = "ImmutableId" in request.headers.get("prefer", "")
        text = html.unescape(re.sub(r"<[^>]+>", " ", message["body"]["content"]))
        return {
            **{key: value for key, value in message.items() if key not in ("folder", "attachments")},
            # Without the header, IDs change when a message moves, as in the real service.
            "id": message["id"] if immutable else f"{message['id']}~{message['folder']}",
            "bodyPreview": " ".join(text.split())[:255],
            "hasAttachments": any(not entry["isInline"] for entry in message["attachments"]),
        }

    not_found = lambda: graph_error(404, "ErrorItemNotFound", "The specified object was not found in the store.")  # noqa: E731

    @app.get("/graph/v1.0/me")
    def me():
        return {"displayName": sim.account["name"], "mail": sim.account["email"], "userPrincipalName": sim.account["email"]}

    def folder_info(name: str) -> dict:
        items = [m for m in sim.messages.values() if m["folder"] == names[name]]
        return {"id": name, "unreadItemCount": sum(not m["isRead"] for m in items), "totalItemCount": len(items)}

    @app.get("/graph/v1.0/me/mailFolders/{name}")
    def folder(name: str):
        return folder_info(name)

    @app.post("/graph/v1.0/$batch")
    async def batch(request: Request):
        answers = []
        for entry in (await request.json())["requests"]:
            name = entry["url"].split("/")[3].split("?")[0]
            if "/messages" in entry["url"]:
                count = sum(
                    m["folder"] == "inbox" and not m["isRead"] and m["inferenceClassification"] == "focused"
                    for m in sim.messages.values()
                )
                body = {"@odata.count": count, "value": []}
            else:
                body = folder_info(name)
            answers.append({"id": entry["id"], "status": 200, "body": body})
        return {"responses": answers}

    @app.get("/graph/v1.0/me/mailFolders/{name}/messages")
    def list_messages(name: str, request: Request):
        query = dict(request.query_params)
        search, order, filters = query.get("$search"), query.get("$orderby", ""), query.get("$filter", "")
        if search and (order or filters):
            return graph_error(400, "SearchWithOrderBy", "The query parameter '$orderby' is not supported with '$search'.")
        if filters and order and not filters.startswith(order.split()[0]):
            return graph_error(400, "InefficientFilter", "The restriction or sort order is too complex for this operation.")
        items = [m for m in sim.messages.values() if m["folder"] == names[name]]
        if "inferenceClassification eq 'focused'" in filters:
            items = [m for m in items if m["inferenceClassification"] == "focused"]
        if search:
            words = json.loads(search).lower().split()
            items = [m for m in items if all(word in json.dumps(m, ensure_ascii=False).lower() for word in words)]
        items.sort(key=lambda m: m["sentDateTime" if order.startswith("sent") else "receivedDateTime"], reverse=True)
        top, skip = int(query.get("$top", 10)), int(query.get("$skip", 0))
        page = {"value": [view(m, request) for m in items[skip : skip + top]]}
        if skip + top < len(items):
            query["$skip"] = str(skip + top)
            page["@odata.nextLink"] = f"{str(request.url).split('?')[0]}?{urlencode(query, quote_via=quote)}"
        return page

    def draft_from(body: dict, base: dict | None = None) -> dict:
        me = [sim.account["name"], sim.account["email"]]
        message = base or sim.add_message("drafts", sender=me, to=[], subject="", content="", draft=True)
        for field in ("subject", "body", "toRecipients", "ccRecipients", "isRead"):
            if field in body:
                message[field] = body[field]
        return message

    @app.post("/graph/v1.0/me/messages", status_code=201)
    async def create_draft(request: Request):
        fault = sim.next_fault("draft")
        if fault == "reject":
            return graph_error(400, "ErrorInvalidRecipients", "At least one recipient is not valid.")
        if fault == "drop":
            return Dropped()
        with sim.lock:
            return view(draft_from(await request.json()), request)

    @app.get("/graph/v1.0/me/messages/{identifier}")
    def read(identifier: str, request: Request):
        message = find(identifier)
        return view(message, request) if message else not_found()

    @app.patch("/graph/v1.0/me/messages/{identifier}")
    async def change(identifier: str, request: Request):
        message = find(identifier)
        return view(draft_from(await request.json(), message), request) if message else not_found()

    @app.delete("/graph/v1.0/me/messages/{identifier}")
    def delete(identifier: str):
        message = find(identifier)
        if not message:
            return not_found()
        del sim.messages[message["id"]]
        return Response(status_code=204)

    @app.post("/graph/v1.0/me/messages/{identifier}/move")
    async def move(identifier: str, request: Request):
        message = find(identifier)
        if not message:
            return not_found()
        message["folder"] = names[(await request.json())["destinationId"]]
        return view(message, request)

    @app.post("/graph/v1.0/me/messages/{identifier}/{action}")
    def act(identifier: str, action: str, request: Request):
        message = find(identifier)
        if not message:
            return not_found()
        if action != "send":
            original = f"<html><body><hr><p>From: {message['from']['emailAddress']['address']}</p>{message['body']['content']}</body></html>"
            draft = draft_from({"body": {"contentType": "html", "content": original}})
            if action == "createForward":
                draft["attachments"] = list(message["attachments"])
            return JSONResponse(view(draft, request), status_code=201)

        with sim.lock:
            fault = sim.next_fault("send")
            if fault == "drop_before":  # The request was lost; nothing was sent.
                return Dropped()
            if fault == "reject":
                return graph_error(400, "ErrorInvalidRecipients", "At least one recipient is not valid.")
            if fault == "rate_limit":
                return graph_error(429, "TooManyRequests", "Too many requests.", {"Retry-After": "1"})
            if fault == "quota":
                return graph_error(403, "ErrorExceededMessageLimit", "The message limit has been reached.")
            if not message["isDraft"]:
                return graph_error(400, "ErrorInvalidOperation", "The message has already been sent.")
            message.update(isDraft=False, isRead=True, folder="sent", sentDateTime=iso(datetime.now(UTC)))
            message["receivedDateTime"] = message["sentDateTime"]
            sim.deliveries.append(
                {
                    "to": [person["emailAddress"]["address"] for person in message["toRecipients"]],
                    "cc": [person["emailAddress"]["address"] for person in message["ccRecipients"]],
                    "subject": message["subject"],
                    "html": message["body"]["content"],
                }
            )
            if fault == "vanish_after":  # Sent, but no copy can be found afterwards.
                del sim.messages[message["id"]]
            if fault in ("drop_after", "vanish_after"):  # It was sent; only the answer was lost.
                return Dropped()
            if fault == "error_after":
                return graph_error(504, "GatewayTimeout", "The service timed out.")
        return Response(status_code=202)

    @app.get("/graph/v1.0/me/messages/{identifier}/attachments")
    def attachments(identifier: str):
        message = find(identifier)
        return {"value": message["attachments"]} if message else not_found()

    @app.get("/graph/v1.0/me/messages/{identifier}/attachments/{attachment}")
    def attachment_info(identifier: str, attachment: str):
        message = find(identifier)
        entry = next((e for e in message["attachments"] if e["id"] == attachment), None) if message else None
        return entry or not_found()

    @app.get("/graph/v1.0/me/messages/{identifier}/attachments/{attachment}/$value")
    def attachment_data(identifier: str, attachment: str):
        return Response(f"Simulated contents of {attachment}".encode(), media_type="application/octet-stream")

    # Google

    def google_error(status: int, state: str, message: str) -> JSONResponse:
        return JSONResponse({"error": {"code": status, "status": state, "message": message}}, status_code=status)

    @app.get("/google/userinfo")
    def userinfo():
        return {"email": sim.account["email"], "name": sim.account["name"]}

    @app.get("/drive/v3/files")
    def files():
        now = iso(datetime.now(UTC))
        return {"files": [{"id": key, "name": book["title"], "modifiedTime": now} for key, book in sim.spreadsheets.items()]}

    def sheet_fault(operation: str) -> Response | None:
        fault = sim.next_fault(operation)
        if fault == "forbidden":
            return google_error(403, "PERMISSION_DENIED", "The caller does not have permission")
        if fault == "unavailable":
            return google_error(503, "UNAVAILABLE", "The service is currently unavailable.")
        if fault == "drop":
            return Dropped()
        return None

    missing = lambda: google_error(404, "NOT_FOUND", "Requested entity was not found.")  # noqa: E731

    @app.get("/sheets/v4/spreadsheets/{book}")
    def spreadsheet(book: str):
        if book not in sim.spreadsheets:
            return missing()
        return {
            "properties": {"title": sim.spreadsheets[book]["title"]},
            "sheets": [
                {
                    "properties": {
                        "sheetId": w["id"],
                        "title": w["title"],
                        "sheetType": "GRID",
                        "gridProperties": {"rowCount": 1000, "columnCount": 26},
                    }
                }
                for w in sim.spreadsheets[book]["worksheets"].values()
            ],
        }

    def grid(book: str, area: dict) -> tuple[list[list[str]], int, int, int, int]:
        rows = sim.spreadsheets[book]["worksheets"][area["sheetId"]]["rows"]
        return (
            rows,
            area.get("startRowIndex", 0),
            min(area.get("endRowIndex", 1000), 1000),
            area.get("startColumnIndex", 0),
            area.get("endColumnIndex", 26),
        )

    @app.post("/sheets/v4/spreadsheets/{book}/values:batchGetByDataFilter")
    async def read_values(book: str, request: Request):
        if failure := sheet_fault("sheet_read"):
            return failure
        if book not in sim.spreadsheets:
            return missing()
        ranges = []
        for data_filter in (await request.json())["dataFilters"]:
            rows, top, bottom, left, right = grid(book, data_filter["gridRange"])
            values = [row[left:right] for row in rows[top:bottom]]
            for row in values:
                while row and row[-1] == "":
                    row.pop()
            while values and not values[-1]:
                values.pop()
            ranges.append({"dataFilters": [data_filter], "valueRange": {"values": values} if values else {}})
        return {"valueRanges": ranges}

    @app.post("/sheets/v4/spreadsheets/{book}/values:batchUpdateByDataFilter")
    async def write_values(book: str, request: Request):
        if failure := sheet_fault("sheet_write"):
            return failure
        body = await request.json()
        cells = 0
        with sim.lock:
            for entry in body["data"]:
                rows, top, _, left, _ = grid(book, entry["dataFilter"]["gridRange"])
                for r, values in enumerate(entry["values"]):
                    while len(rows) <= top + r:
                        rows.append([])
                    row = rows[top + r]
                    for c, value in enumerate(values):
                        row.extend([""] * (left + c + 1 - len(row)))
                        row[left + c] = value
                        cells += 1
                        sim.sheet_writes.append(
                            {"row": top + r + 1, "column": left + c, "value": value, "input": body["valueInputOption"]}
                        )
        return {"totalUpdatedCells": cells}

    return app


def stop_with_parent(server: uvicorn.Server) -> None:
    def watch() -> None:
        while sys.stdin.buffer.read(1024):
            pass
        server.should_exit = True

    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    port = int(os.environ.get("BMM_SIMULATOR_PORT", "8799"))
    simulator_server = uvicorn.Server(
        uvicorn.Config(create_app(Simulator(extra_messages=60)), host="127.0.0.1", port=port, log_level="warning")
    )
    if os.environ.get("BMM_WATCH_STDIN") == "1":
        stop_with_parent(simulator_server)
    simulator_server.run()
