from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..models.mail import (
    ConnectRequest,
    ConnectResult,
    Folder,
    FolderId,
    MessageDetail,
    MessagePage,
    MessageUpdate,
    OutlookStatus,
)
from .deps import Context

router = APIRouter(prefix="/api/outlook", tags=["outlook"])


@router.get("/status")
def status(context: Context) -> OutlookStatus:
    return context.outlook.status()


@router.post("/connect")
def connect(request: ConnectRequest, context: Context) -> ConnectResult:
    if request.method == "oauth":
        return ConnectResult(auth_url=context.outlook.start_sign_in(request.email.strip()))
    context.outlook.connect_with_password(request.email, request.password.get_secret_value())
    return ConnectResult(connected=True)


@router.post("/disconnect")
def disconnect(context: Context) -> OutlookStatus:
    context.outlook.disconnect()
    return context.outlook.status()


@router.get("/folders")
def folders(context: Context) -> dict[str, list[Folder]]:
    return {"items": context.outlook.provider().folders()}


@router.get("/messages")
def messages(
    context: Context,
    folder: FolderId = "inbox",
    q: Annotated[str, Query(max_length=200)] = "",
    cursor: Annotated[str | None, Query(max_length=4000)] = None,
) -> MessagePage:
    return context.outlook.provider().messages(folder, q.strip(), cursor)


@router.get("/messages/{message_id}")
def message(message_id: str, context: Context) -> MessageDetail:
    return context.outlook.provider().message(message_id)


@router.patch("/messages/{message_id}")
def update_message(message_id: str, update: MessageUpdate, context: Context) -> dict:
    context.outlook.provider().set_read(message_id, update.is_read)
    return {"ok": True}


@router.delete("/messages/{message_id}")
def delete_message(message_id: str, context: Context, permanent: bool = False) -> dict:
    context.outlook.provider().delete(message_id, permanent)
    return {"ok": True}


@router.get("/messages/{message_id}/attachments/{attachment_id}")
def attachment(message_id: str, attachment_id: str, context: Context) -> Response:
    file = context.outlook.provider().attachment(message_id, attachment_id)
    return Response(
        file.data,
        # Always a download, never a page of the app: attachments can contain scripts.
        media_type=file.content_type if file.content_type.startswith("image/") else "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file.name, safe='')}",
            "X-Content-Type-Options": "nosniff",
        },
    )
