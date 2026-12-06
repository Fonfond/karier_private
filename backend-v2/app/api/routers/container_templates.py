"""CRUD универсальных контейнерных шаблонов (этап 4).

Новый API: ``/api/container-templates``. Старая библиотека блоков
``/api/schema/blocks`` продолжает работать и читает ту же таблицу
``gis.container_templates`` (см. ``app/services/schema_blocks.py``).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_admin
from app.db.session import get_db
from app.models import Employee
from app.schemas.container import (
    ContainerInstantiateIn,
    ContainerInstantiateOut,
    ContainerTemplateIn,
    ContainerTemplateListOut,
    ContainerTemplateOut,
    ContainerTemplateUpdate,
    ContainerValidationIn,
)
from app.services import container_templates as service

router = APIRouter(prefix="/container-templates", tags=["container-templates"])


def _out(row) -> ContainerTemplateOut:
    return ContainerTemplateOut(**service.template_out(row))


@router.get("", response_model=ContainerTemplateListOut, summary="Контейнерные шаблоны")
def list_container_templates(
    include_inactive: bool = Query(default=False, description="Показать и архивные шаблоны"),
    kind: str | None = Query(default=None, pattern="^(schema_block|equipment)$"),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> ContainerTemplateListOut:
    rows = service.list_templates(
        db, include_inactive=include_inactive, kind=kind
    )
    return ContainerTemplateListOut(items=[_out(row) for row in rows], total=len(rows))


@router.post(
    "/validate",
    summary="Проверить шаблон без сохранения (конструктор)",
)
def validate_container_template(
    payload: ContainerValidationIn,
    _: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    service.validate_template(
        db,
        kind=payload.kind,
        template_json=payload.template_json,
        code=payload.code,
    )
    return {"valid": True, "kind": payload.kind}


@router.get("/{code}", response_model=ContainerTemplateOut, summary="Шаблон по коду")
def get_container_template(
    code: str,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> ContainerTemplateOut:
    return _out(service.get_template(db, code))


@router.post(
    "",
    response_model=ContainerTemplateOut,
    status_code=201,
    summary="Создать контейнерный шаблон (админ)",
)
def create_container_template(
    payload: ContainerTemplateIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ContainerTemplateOut:
    return _out(service.create_template(db, payload, actor=admin))


@router.patch(
    "/{template_id}",
    response_model=ContainerTemplateOut,
    summary="Изменить контейнерный шаблон (админ)",
)
def update_container_template(
    template_id: uuid.UUID,
    payload: ContainerTemplateUpdate,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ContainerTemplateOut:
    row = service.get_template_any(db, template_id)
    return _out(service.update_template(db, row, payload, actor=admin))


@router.delete(
    "/{template_id}",
    response_model=ContainerTemplateOut,
    summary="Архивировать контейнерный шаблон (админ)",
)
def delete_container_template(
    template_id: uuid.UUID,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ContainerTemplateOut:
    row = service.get_template_any(db, template_id)
    return _out(service.deactivate_template(db, row, actor=admin))


@router.post(
    "/{code}/instantiate",
    response_model=ContainerInstantiateOut,
    status_code=201,
    summary="Создать экземпляр шаблона: родитель и дети одной транзакцией",
)
def instantiate_container_template(
    code: str,
    payload: ContainerInstantiateIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ContainerInstantiateOut:
    row = service.get_template(db, code)
    return ContainerInstantiateOut(
        **service.instantiate(
            db,
            row,
            admin,
            x=payload.x,
            y=payload.y,
            name=payload.name,
            cells_per_section=payload.cells_per_section,
        )
    )
