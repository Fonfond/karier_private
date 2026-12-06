"""Pydantic-схемы модульной конфигурации интерфейса (этап 5)."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, StrictBool


class UiModuleOut(BaseModel):
    """Один модуль каталога вместе с текущим состоянием."""

    id: str
    label: str
    group: str
    kind: Literal["module", "card_tab"]
    description: str = ""
    default_enabled: bool
    enabled: bool
    sort_order: int


class UiGroupOut(BaseModel):
    """Группа переключателей для админ-вкладки «Интерфейс и виджеты»."""

    code: str
    label: str
    items: list[str]


class UiSiteRefOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class UiConfigOut(BaseModel):
    """Ответ GET /api/ui/config: стабильная форма с resolved-флагами.

    ``version`` — версия контракта, ``catalog_version`` — версия каталога.
    ``modules`` — карта ``{module_id: enabled}`` для feature-flags на клиенте,
    ``items``/``groups`` — тот же каталог с подписями для админки.
    """

    version: int
    catalog_version: str
    #: None — в БД ещё нет ни одной площадки: отдаём дефолт «всё включено».
    site: UiSiteRefOut | None = None
    modules: dict[str, bool]
    items: list[UiModuleOut]
    groups: list[UiGroupOut]
    has_overrides: bool


class UiConfigUpdate(BaseModel):
    """PUT /api/ui/config: частичное обновление флагов.

    Передаются только изменяемые модули. ``StrictBool`` не пропускает строки
    и числа: ``"false"``/``0`` — это 422, а не «включено».
    """

    modules: dict[str, StrictBool] = Field(
        ...,
        description="Флаги модулей: {module_id: true|false}",
    )


class UiConfigUpdateOut(UiConfigOut):
    """Ответ PUT: та же форма конфигурации + результат сохранения."""

    #: false — конфигурация уже была такой (идемпотентный повторный PUT).
    changed: bool
    #: diff по изменённым модулям: {id: {"from": bool, "to": bool}}.
    changed_modules: dict[str, dict[str, bool]]
