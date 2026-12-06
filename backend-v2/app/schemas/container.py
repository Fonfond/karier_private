"""Pydantic-схемы контейнерных шаблонов этапа 4."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TemplateKind = Literal["schema_block", "equipment"]
BlockType = Literal["composite", "simple"]


class ContainerTemplateIn(BaseModel):
    """Создание шаблона: блок схемы или состав комплектного оборудования."""

    code: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=2, max_length=128)
    icon: str | None = Field(default=None, max_length=16)
    kind: TemplateKind = "equipment"
    block_type: BlockType | None = None
    parent_type_id: uuid.UUID | None = None
    template_json: dict[str, Any] | list[Any] = {}
    is_active: bool = True
    sort: int = 100
    description: str | None = None


class ContainerTemplateUpdate(BaseModel):
    code: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=2, max_length=128)
    icon: str | None = Field(default=None, max_length=16)
    kind: TemplateKind | None = None
    block_type: BlockType | None = None
    parent_type_id: uuid.UUID | None = None
    template_json: dict[str, Any] | list[Any] | None = None
    is_active: bool | None = None
    sort: int | None = None
    description: str | None = None


class ContainerTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    icon: str | None = None
    kind: str = "equipment"
    block_type: str | None = None
    parent_type_id: uuid.UUID | None = None
    parent_type_code: str | None = None
    template_json: dict[str, Any] | list[Any] = {}
    is_active: bool = True
    sort: int = 100
    children_count: int = 0
    external_ports: int = 0
    roles: list[str] = []
    has_disconnector: bool = False
    description: str | None = None
    created_at: datetime
    updated_at: datetime


class ContainerTemplateListOut(BaseModel):
    items: list[ContainerTemplateOut]
    total: int


class ContainerInstantiateIn(BaseModel):
    x: float
    y: float
    name: str | None = Field(default=None, max_length=255)
    cells_per_section: int | None = Field(
        default=None, ge=1, le=50, description="Параметр ПС: число ячеек секции"
    )


class ContainerInstantiateOut(BaseModel):
    asset_id: uuid.UUID
    code: str
    name: str
    template_code: str
    kind: str
    parent_type_code: str | None = None
    children: int
    child_ids: list[uuid.UUID] = []
    disconnector_id: uuid.UUID | None = None


class ContainerValidationIn(BaseModel):
    """Проверка шаблона без сохранения (для конструктора UI)."""

    kind: TemplateKind = "equipment"
    code: str | None = None
    parent_type_id: uuid.UUID | None = None
    template_json: dict[str, Any] | list[Any] = {}
