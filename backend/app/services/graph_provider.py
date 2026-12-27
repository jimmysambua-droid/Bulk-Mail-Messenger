"""Outlook through the Microsoft Graph API."""

import logging
from collections.abc import Callable
from datetime import datetime
from urllib.parse import quote

import httpx

from ..models.mail import (
    FOLDERS,
    Account,
    Address,
    AttachmentContent,
    AttachmentInfo,
    ComposePayload,
    Folder,
    FolderId,
    MessageDetail,
    MessagePage,
    MessageSummary,
    OutgoingEmail,
    Submission,
)
from ..security.oauth import NEVER_SENT
from ..utils import html as markup
from ..utils.errors import AppError, NotConnected, NotFound, RateLimited, ServiceError, Unreachable
from .mail_provider import SendingBlocked, SendRejected, SendUncertain

logger = logging.getLogger("bmm.graph")

PAGE_SIZE = 25
WELL_KNOWN: dict[FolderId, str] = {
    "inbox": "inbox",
    "drafts": "drafts",
    "sent": "sentitems",
    "deleted": "deleteditems",
    "junk": "junkemail",
}
SUMMARY_FIELDS = (
    "id,subject,from,toRecipients,bodyPreview,receivedDateTime,sentDateTime,"
    "isRead,isDraft,hasAttachments,inferenceClassification"
)
# Graph requires the sorted property to come first in the filter.
FOCUSED = "receivedDateTime ge 1900-01-01T00:00:00Z and inferenceClassification eq 'focused'"
REPLY_ACTIONS = {"reply": "createReply", "reply_all": "createReplyAll", "forward": "createForward"}
BLOCKED_CODES = {
    "ErrorExceededMessageLimit",
    "ErrorMessageSubmissionBlocked",
    "ErrorAccountSuspend",
    "ErrorQuotaExceeded",
    "ErrorSubmissionQuotaExceeded",
}


class GraphError(ServiceError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"Outlook couldn't do that: {message or code or status}")
        self.http_status = status
        self.graph_code = code


class ConnectionLost(ServiceError):
    def __init__(self) -> None:
        super().__init__("The connection to Outlook dropped. Try again.")


class GraphProvider:
    def __init__(self, base_url: str, access_token: Callable[..., str], http: httpx.Client):
        self._base = base_url
        self._access_token = access_token
        self._http = http

    def close(self) -> None:
        pass

    # Account and folders

    def account(self) -> Account:
        me = self._json("GET", "/me", params={"$select": "displayName,mail,userPrincipalName"})
        self._json("GET", "/me/mailFolders/inbox", params={"$select": "id"})
        email = me.get("mail") or me["userPrincipalName"]
        return Account(method="oauth", email=email, name=me.get("displayName") or email)

    def folders(self) -> list[Folder]:
        select = "$select=unreadItemCount,totalItemCount"
        focused = "$filter=isRead eq false and inferenceClassification eq 'focused'&$count=true&$top=1&$select=id"
        requests = [
            {"id": folder, "method": "GET", "url": f"/me/mailFolders/{name}?{select}"} for folder, name in WELL_KNOWN.items()
        ]
        requests.append({"id": "focused", "method": "GET", "url": f"/me/mailFolders/inbox/messages?{focused}"})
        answers = self._json("POST", "/$batch", json={"requests": requests})["responses"]
        bodies = {answer["id"]: answer["body"] for answer in answers if answer["status"] == 200}
        folders = [
            Folder(id=folder, name=name, unread=bodies[folder]["unreadItemCount"], total=bodies[folder]["totalItemCount"])
            for folder, name in FOLDERS.items()
            if folder in bodies
        ]
        for folder in folders:
            if folder.id == "inbox" and "@odata.count" in bodies.get("focused", {}):
                folder.unread = bodies["focused"]["@odata.count"]
        return folders

    # Reading

    def messages(self, folder: FolderId, query: str, cursor: str | None) -> MessagePage:
        if cursor:
            # The cursor comes back from the page. Only follow it to Graph itself, never elsewhere with our token.
            if not cursor.startswith(f"{self._base}/me/"):
                raise AppError("That page link isn't valid. Refresh the list.")
            page = self._json("GET", cursor)
        else:
            params = {"$top": str(PAGE_SIZE), "$select": SUMMARY_FIELDS}
            if query:
                # Matches sender, address, subject and body. Can't be combined with $filter or $orderby.
                escaped = query.replace("\\", "\\\\").replace('"', '\\"')
                params["$search"] = f'"{escaped}"'
            else:
                params["$orderby"] = "sentDateTime desc" if folder == "sent" else "receivedDateTime desc"
                if folder == "inbox":
                    params["$filter"] = FOCUSED
            page = self._json("GET", f"/me/mailFolders/{WELL_KNOWN[folder]}/messages", params=params)
        items = page["value"]
        if folder == "inbox":
            items = [item for item in items if item.get("inferenceClassification") != "other"]
        return MessagePage(items=[_summary(item) for item in items], next_cursor=page.get("@odata.nextLink"))

    def message(self, message_id: str) -> MessageDetail:
        item = self._json("GET", _path(message_id), params={"$select": f"{SUMMARY_FIELDS},ccRecipients,body"})
        body = item["body"]
        content = body["content"] if body["contentType"].lower() == "html" else markup.from_text(body["content"])
        attachments = []
        if item.get("hasAttachments") or "cid:" in content:
            fields = "id,name,size,contentType,isInline"
            found = self._json(
                "GET",
                f"{_path(message_id)}/attachments",
                params={"$select": f"{fields},microsoft.graph.fileAttachment/contentId"},
            )["value"]
            for entry in found:
                content_id = (entry.get("contentId") or "").strip("<>")
                if content_id and f"cid:{content_id}" in content:
                    url = f"/api/outlook/messages/{quote(message_id, safe='')}/attachments/{quote(entry['id'], safe='')}"
                    content = content.replace(f"cid:{content_id}", url)
                elif not entry.get("isInline"):
                    attachments.append(_attachment(entry))
        return MessageDetail(
            **_summary(item).model_dump(),
            cc=[_address(person) for person in item.get("ccRecipients", [])],
            html=content,
            attachments=attachments,
        )

    def attachment(self, message_id: str, attachment_id: str) -> AttachmentContent:
        path = f"{_path(message_id)}/attachments/{quote(attachment_id, safe='')}"
        info = self._json("GET", path, params={"$select": "id,name,size,contentType"})
        data = self._request("GET", f"{path}/$value").content
        return AttachmentContent(name=info["name"], content_type=info.get("contentType") or "application/octet-stream", data=data)

    def set_read(self, message_id: str, is_read: bool) -> None:
        self._request("PATCH", _path(message_id), json={"isRead": is_read})

    def delete(self, message_id: str, permanent: bool) -> None:
        if permanent:
            self._request("DELETE", _path(message_id))
        else:
            self._request("POST", f"{_path(message_id)}/move", json={"destinationId": "deleteditems"})

    # Single messages

    def save_draft(self, payload: ComposePayload) -> str:
        if payload.draft_id:
            self._request("PATCH", _path(payload.draft_id), json=_message(payload.to, payload.subject, payload.html))
            return payload.draft_id
        if payload.mode == "new" or not payload.source_id:
            return self._json("POST", "/me/messages", json=_message(payload.to, payload.subject, payload.html))["id"]
        # Graph builds the quoted original, the thread headers and any forwarded attachments.
        draft = self._json("POST", f"{_path(payload.source_id)}/{REPLY_ACTIONS[payload.mode]}", json={})
        quoted = markup.prepend_to_body(draft["body"]["content"], payload.html)
        self._request(
            "PATCH", _path(draft["id"]), json={**_message(payload.to, payload.subject, quoted), "ccRecipients": []}
        )
        return draft["id"]

    def send_message(self, payload: ComposePayload) -> None:
        self._submit(self.save_draft(payload))

    # Bulk sending. A draft can be sent only once, so submitting the same identifier again can't duplicate it.

    def prepare(self, email: OutgoingEmail) -> str:
        message = _message([email.to], email.subject, email.html)
        if email.to_name:
            message["toRecipients"][0]["emailAddress"]["name"] = email.to_name
        try:
            return self._json("POST", "/me/messages", json=message)["id"]
        except ConnectionLost as error:
            # At worst this leaves an unused draft behind.
            raise Unreachable(error.message) from error
        except GraphError as error:
            if error.http_status >= 500:
                raise Unreachable("Outlook is having trouble right now.") from error
            raise _send_error(error) from error

    def submit(self, identifier: str, email: OutgoingEmail) -> None:
        self._submit(identifier)

    def check(self, identifier: str) -> Submission:
        try:
            item = self._json("GET", _path(identifier), params={"$select": "isDraft,sentDateTime"})
        except NotFound:
            return Submission(state="unknown")
        if item["isDraft"]:
            return Submission(state="not_sent")
        return Submission(state="sent", sent_at=datetime.fromisoformat(item["sentDateTime"]))

    def discard(self, identifier: str) -> None:
        if self.check(identifier).state == "not_sent":
            self._request("DELETE", _path(identifier))

    def _submit(self, message_id: str) -> None:
        try:
            self._request("POST", f"{_path(message_id)}/send")
        except ConnectionLost as error:
            raise SendUncertain from error
        except GraphError as error:
            if error.http_status >= 500:
                raise SendUncertain from error
            raise _send_error(error) from error

    # Transport

    def _json(self, method: str, path: str, **options) -> dict:
        return self._request(method, path, **options).json()

    def _request(self, method: str, path: str, **options) -> httpx.Response:
        url = path if path.startswith(self._base) else f"{self._base}{path}"
        token = self._access_token()
        response = self._attempt(method, url, token, options)
        if response.status_code == 401:
            response = self._attempt(method, url, self._access_token(rejected=token), options)
        if response.is_success:
            return response
        self._raise(response)

    def _attempt(self, method: str, url: str, token: str, options: dict) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {token}",
            # Immutable IDs stay the same when a message moves from Drafts to Sent Items.
            "Prefer": 'IdType="ImmutableId"',
        }
        try:
            return self._http.request(method, url, headers=headers, **options)
        except NEVER_SENT as error:
            raise Unreachable("Can't reach Outlook. Check your internet connection.") from error
        except httpx.TransportError as error:
            raise ConnectionLost from error

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        try:
            error = response.json().get("error", {})
        except ValueError:
            error = {}
        code, message = str(error.get("code", "")), str(error.get("message", ""))
        logger.warning("Graph answered %s %s", response.status_code, code)
        if response.status_code == 401:
            raise NotConnected("Outlook no longer accepts this sign-in. Reconnect the account.", code="sign_in_expired")
        if response.status_code == 404:
            raise NotFound("That message isn't there any more. It may have been moved or deleted.")
        if response.status_code == 429:
            raise RateLimited("Outlook asked the app to slow down. Try again shortly.", _retry_after(response))
        raise GraphError(response.status_code, code, message)


def _retry_after(response: httpx.Response) -> float:
    try:
        return min(3600.0, max(1.0, float(response.headers["Retry-After"])))
    except (KeyError, ValueError):
        return 60.0


def _send_error(error: GraphError) -> ServiceError:
    if error.graph_code in BLOCKED_CODES:
        return SendingBlocked(f"Outlook has stopped this account from sending for now. {error.message}")
    return SendRejected(error.message)


def _path(message_id: str) -> str:
    return f"/me/messages/{quote(message_id, safe='')}"


def _message(to: list[str], subject: str, html: str) -> dict:
    return {
        "subject": subject,
        "body": {"contentType": "HTML", "content": html},
        "toRecipients": [{"emailAddress": {"address": address}} for address in to],
    }


def _address(person: dict | None) -> Address:
    details = (person or {}).get("emailAddress", {})
    email = details.get("address") or ""
    name = details.get("name") or ""
    return Address(name="" if name == email else name, email=email)


def _summary(item: dict) -> MessageSummary:
    return MessageSummary(
        id=item["id"],
        subject=item.get("subject") or "",
        sender=_address(item.get("from")),
        to=[_address(person) for person in item.get("toRecipients", [])],
        preview=" ".join((item.get("bodyPreview") or "").split()),
        date=item.get("receivedDateTime") or item.get("sentDateTime") or "",
        is_read=item.get("isRead", True),
        is_draft=item.get("isDraft", False),
        has_attachments=item.get("hasAttachments", False),
    )


def _attachment(entry: dict) -> AttachmentInfo:
    return AttachmentInfo(
        id=entry["id"],
        name=entry.get("name") or "attachment",
        size=entry.get("size") or 0,
        content_type=entry.get("contentType") or "application/octet-stream",
    )
