"""Admin panel API: hub settings behind the panel's random address.

The prefix segment is the same capability `core/admin.py` gives the page, not a
stable route: `/api/{token}/settings`. A wrong token is answered as any unknown
`/api/...` path (`404 not_found`), so the endpoint cannot be discovered by
probing; a right token still needs an admin session (`api/deps.py`). The routes
stay out of the OpenAPI schema for the same reason — the panel address is not
advertised, it is handed to the admin by `/api/auth/me`.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as OrmSession

from ..core.db import get_db
from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..models.user import User
from ..schemas.app_settings import (
    AdminChangeOut,
    AdminFieldOut,
    AdminGroupOut,
    AdminSettingsOut,
    AdminSettingsPatch,
)
from ..services import app_settings
from ..services import soundfonts
from .deps import get_admin_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["panel"], include_in_schema=False)


def _invalid(field: str) -> ApiError:
    """`422` in the shape every rejected field uses."""
    return ApiError(
        422,
        ErrorCode.VALIDATION_ERROR,
        details=[{"field": field, "reason": "invalid"}],
    )


def _out(db: OrmSession) -> AdminSettingsOut:
    """Effective values, env defaults, the form and who changed what."""
    values = app_settings.current()
    defaults = app_settings.defaults()

    changes: dict[str, AdminChangeOut] = {}
    for row in app_settings.stored(db):
        if row.key not in app_settings.BY_KEY:
            continue
        changes[row.key] = AdminChangeOut(
            at=row.updated_at,
            by=row.user.username if row.user is not None else None,
        )

    groups = [
        AdminGroupOut(
            id=group,
            fields=[
                AdminFieldOut(
                    key=spec.key,
                    group=spec.group,
                    kind=spec.kind,
                    unit=spec.unit,
                    min=spec.minimum,
                    max=spec.maximum,
                )
                for spec in app_settings.SPECS
                if spec.group == group
            ],
        )
        for group in app_settings.GROUPS
    ]

    options = app_settings.bank_options()
    if values.soundfont_bank not in options:
        options.insert(0, values.soundfont_bank)

    def plain(source: app_settings.Values) -> dict[str, int | bool | str]:
        return {spec.key: getattr(source, spec.key) for spec in app_settings.SPECS}

    return AdminSettingsOut(
        groups=groups,
        values=plain(values),
        defaults=plain(defaults),
        overridden=list(app_settings.active_keys()),
        bank_options=options,
        readonly=app_settings.readonly(),
        changes=changes,
    )


@router.get("/{token}/settings", response_model=AdminSettingsOut)
def read_settings(
    token: str,
    _: User = Depends(get_admin_user),
    db: OrmSession = Depends(get_db),
) -> AdminSettingsOut:
    return _out(db)


@router.put("/{token}/settings", response_model=AdminSettingsOut)
def save_settings(
    token: str,
    payload: AdminSettingsPatch,
    actor: User = Depends(get_admin_user),
    db: OrmSession = Depends(get_db),
) -> AdminSettingsOut:
    patch: dict[str, Any] = payload.model_dump(exclude_unset=True, exclude_none=True)
    reset = patch.pop("reset", [])

    bank = patch.get("soundfont_bank")
    if bank is not None and not app_settings.safe_bank_name(bank):
        raise _invalid("soundfont_bank")
    for key in reset:
        if key not in app_settings.BY_KEY:
            raise _invalid("reset")

    try:
        app_settings.save(db, patch, reset=reset, actor=actor)
    except ValueError as exc:  # the panel is the last writer, not the validator
        raise _invalid("body") from exc
    if "soundfont_bank" in patch or "soundfont_bank" in reset:
        # The bank setting is live: derive its gen bank now, not at the next
        # start, so generated tracks get the new sound immediately. `report`
        # turns a missing or unusable file into a warning, never into a 500.
        try:
            soundfonts.report()
        except Exception:  # noqa: BLE001 - the setting is saved either way
            logger.warning("soundfont rebuild after a panel save failed", exc_info=True)
    return _out(db)
