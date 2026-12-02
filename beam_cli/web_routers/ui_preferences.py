"""``/api/ui-preferences``: machine-level UI preferences store."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from beam_cli import ui_preferences

router = APIRouter()


class PreferencesPatch(BaseModel):
    values: dict[str, Optional[str]] = Field(default_factory=dict)
    seed: bool = False


@router.get("/api/ui-preferences")
def get_ui_preferences() -> dict:
    try:
        return ui_preferences.read_preferences()
    except ui_preferences.PreferencesBusy as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/api/ui-preferences")
def patch_ui_preferences(body: PreferencesPatch) -> dict:
    try:
        return ui_preferences.write_preferences(body.values, seed=body.seed)
    except ui_preferences.PreferencesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ui_preferences.PreferencesBusy as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
