from typing import Annotated

from fastapi import APIRouter, Query

from ..models.mail import ConnectResult
from ..models.settings import SheetSource
from ..models.sheets import (
    BulkRequest,
    GoogleStatus,
    SheetPreview,
    SpreadsheetFile,
    SpreadsheetInfo,
    ValidationResult,
)
from .deps import Context

router = APIRouter(prefix="/api/sheets", tags=["sheets"])


@router.get("/status")
def status(context: Context) -> GoogleStatus:
    return context.sheets.status()


@router.post("/connect")
def connect(context: Context) -> ConnectResult:
    return ConnectResult(auth_url=context.sheets.start_sign_in())


@router.post("/disconnect")
def disconnect(context: Context) -> GoogleStatus:
    context.sheets.disconnect()
    return context.sheets.status()


@router.get("/spreadsheets")
def spreadsheets(context: Context) -> dict[str, list[SpreadsheetFile]]:
    return {"items": context.sheets.spreadsheets()}


@router.get("/worksheets")
def worksheets(context: Context, spreadsheet: Annotated[str, Query(max_length=2000)]) -> SpreadsheetInfo:
    return context.sheets.worksheets(spreadsheet)


@router.post("/preview")
def preview(source: SheetSource, context: Context) -> SheetPreview:
    return context.contacts.preview(source)


@router.post("/validate")
def validate(request: BulkRequest, context: Context) -> ValidationResult:
    return context.contacts.validate(request)
