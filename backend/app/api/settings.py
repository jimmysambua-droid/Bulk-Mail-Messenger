from fastapi import APIRouter

from ..models.settings import AppSettings, SettingsUpdate
from .deps import Context

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def read_settings(context: Context) -> AppSettings:
    return context.settings.read()


@router.put("")
def update_settings(update: SettingsUpdate, context: Context) -> AppSettings:
    return context.settings.update(update)
