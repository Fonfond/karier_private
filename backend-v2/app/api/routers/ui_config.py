"""API модульной конфигурации интерфейса (этап 5).

* ``GET /api/ui/config`` — любой авторизованный пользователь; отдаёт полную
  resolved-конфигурацию (все модули включены, если конфиг не сохранялся).
* ``PUT /api/ui/config`` — только admin; частично обновляет флаги, валидирует
  известные id и булевы значения, пишет ``audit.audit_log`` (``ui.config_updated``
  с актором и diff) и идемпотентен.

Хранилище — ``gis.sites.ui_modules`` (JSONB, per-site). Без сохранённого
конфига старый интерфейс работает как раньше: по умолчанию всё включено.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_admin
from app.db.session import get_db
from app.models import Employee
from app.schemas.ui_config import UiConfigOut, UiConfigUpdate, UiConfigUpdateOut
from app.services import ui_config as service

router = APIRouter(prefix="/ui", tags=["ui"])


@router.get(
    "/config",
    response_model=UiConfigOut,
    summary="Конфигурация модулей интерфейса",
)
def get_ui_config(
    site_id: uuid.UUID | None = Query(
        default=None,
        description="Площадка (по умолчанию активная); можно не указывать",
    ),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> UiConfigOut:
    return UiConfigOut(**service.config_payload(service.get_site(db, site_id)))


@router.put(
    "/config",
    response_model=UiConfigUpdateOut,
    summary="Сохранить конфигурацию модулей интерфейса (админ)",
)
def update_ui_config(
    payload: UiConfigUpdate,
    site_id: uuid.UUID | None = Query(
        default=None,
        description="Площадка (по умолчанию активная); можно не указывать",
    ),
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UiConfigUpdateOut:
    site, changed = service.apply_update(
        db, modules=payload.modules, actor=admin, site_id=site_id
    )
    body = service.config_payload(site)
    body["changed"] = bool(changed)
    body["changed_modules"] = changed
    return UiConfigUpdateOut(**body)
