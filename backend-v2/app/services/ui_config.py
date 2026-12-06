"""Модульная конфигурация интерфейса (этап 5 «Динамический UI»).

Каталог модулей живёт в коде (``UI_MODULES``), а состояние «включено/выключено»
хранится per-site в ``gis.sites.ui_modules`` (JSONB). Пустой объект ``{}`` —
значение по умолчанию: **все** модули включены, поэтому старый UI и старые
данные работают без изменений.

Резолв конфигурации:

1. берём каталог модулей (id, подпись, группа, значение по умолчанию);
2. поверх накладываем сохранённые в ``ui_modules`` булевы значения;
3. id, которых нет в сохранённом объекте (например, модуль добавлен в каталог
   позже), получают значение по умолчанию — ``true``.

API (``/api/ui/config``) отдаёт resolved-конфигурацию, поэтому клиенту никогда
не нужно знать про частично заполненный JSONB.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError, not_found
from app.models import Site
from app.services import audit

#: Версия контракта ответа GET/PUT /api/ui/config. Меняется только при
#: несовместимом изменении формы ответа (клиент может ориентироваться на неё).
CONFIG_VERSION = 1

#: Версия каталога модулей. Увеличивается при добавлении/переименовании модулей;
#: позволяет клиенту и тестам отличить «новый каталог» от «новых настроек».
CATALOG_VERSION = "2026-12-06.1"

#: Группы модулей для админ-вкладки «Интерфейс и виджеты».
GROUP_MODULES = "modules"
GROUP_ASSET_TABS = "asset_tabs"

UI_GROUPS: tuple[dict[str, str], ...] = (
    {"code": GROUP_MODULES, "label": "Модули интерфейса"},
    {"code": GROUP_ASSET_TABS, "label": "Вкладки карточки объекта"},
)


@dataclass(frozen=True)
class UiModule:
    """Описание модуля интерфейса из каталога."""

    id: str
    label: str
    group: str
    kind: Literal["module", "card_tab"]
    sort_order: int
    description: str = ""
    default_enabled: bool = True


#: Каталог модулей этапа 5. Порядок элементов задаёт порядок переключателей
#: в админке и полей в ответе API. Все модули по умолчанию включены —
#: обратная совместимость: без сохранённого конфига интерфейс прежний.
UI_MODULES: tuple[UiModule, ...] = (
    UiModule(
        id="lighting_masts",
        label="Мачты освещения",
        group=GROUP_MODULES,
        kind="module",
        sort_order=10,
        description="Реестр мачт освещения, виджет дашборда и фильтр карты",
    ),
    UiModule(
        id="lines",
        label="Линии",
        group=GROUP_MODULES,
        kind="module",
        sort_order=20,
        description="Линии электропередачи: реестр, виджеты и фильтр карты",
    ),
    UiModule(
        id="cables",
        label="Кабели",
        group=GROUP_MODULES,
        kind="module",
        sort_order=30,
        description="Кабельный журнал, кабельные связи и виджеты дашборда",
    ),
    UiModule(
        id="schema",
        label="Однолинейная схема",
        group=GROUP_MODULES,
        kind="module",
        sort_order=40,
        description="Схема, её редактор и переходы /map?view=schema",
    ),
    UiModule(
        id="inspections",
        label="Обходы и осмотры",
        group=GROUP_MODULES,
        kind="module",
        sort_order=50,
        description="Журнал обходов, осмотров и чек-листов",
    ),
    UiModule(
        id="defects",
        label="Дефекты",
        group=GROUP_MODULES,
        kind="module",
        sort_order=60,
        description="Дефекты оборудования и работы по ним",
    ),
    UiModule(
        id="documents",
        label="Документы",
        group=GROUP_ASSET_TABS,
        kind="card_tab",
        sort_order=110,
        description="Вкладка «Документы» в карточке объекта",
    ),
    UiModule(
        id="photos",
        label="Фотографии",
        group=GROUP_ASSET_TABS,
        kind="card_tab",
        sort_order=120,
        description="Вкладка «Фото» в карточке объекта",
    ),
    UiModule(
        id="history",
        label="История",
        group=GROUP_ASSET_TABS,
        kind="card_tab",
        sort_order=130,
        description="Вкладка «История» в карточке объекта",
    ),
)

MODULES_BY_ID: dict[str, UiModule] = {module.id: module for module in UI_MODULES}


# --- площадка ---------------------------------------------------------------


def get_site(db: Session, site_id: uuid.UUID | None = None) -> Site | None:
    """Площадка для конфигурации: явно заданная или активная (как ``gis.get_pit``).

    На пустой БД (нет ни одной площадки) возвращает ``None``: GET должен
    отдавать дефолтную конфигурацию «всё включено» даже до сида.
    """
    if site_id is not None:
        site = db.get(Site, site_id)
        if site is None:
            raise not_found("Площадка не найдена")
        return site
    return db.scalar(
        select(Site).where(Site.is_active.is_(True)).order_by(Site.created_at)
    )


# --- резолв конфигурации ----------------------------------------------------


def _stored_flag(stored: dict[str, Any], module: UiModule) -> bool:
    """Значение флага из JSONB с безопасным фолбэком на default.

    Писать в ``ui_modules`` может только этот сервис (булевы значения), но
    колонка — обычный JSONB: ручная правка/старые данные с ``null`` или строкой
    не должны ломать выдачу интерфейса.
    """
    value = stored.get(module.id)
    if isinstance(value, bool):
        return value
    return module.default_enabled


def resolve_modules(site: Site | None) -> dict[str, bool]:
    """Полная карта ``{module_id: enabled}`` с дефолтами для отсутствующих id."""
    stored = (site.ui_modules or {}) if site is not None else {}
    if not isinstance(stored, dict):  # защита от повреждённого JSONB
        stored = {}
    return {module.id: _stored_flag(stored, module) for module in UI_MODULES}


def has_overrides(site: Site | None) -> bool:
    """True, если для площадки сохранён хотя бы один флаг."""
    return bool(site is not None and isinstance(site.ui_modules, dict) and site.ui_modules)


def _catalog_items(resolved: dict[str, bool]) -> list[dict[str, Any]]:
    return [
        {
            "id": module.id,
            "label": module.label,
            "group": module.group,
            "kind": module.kind,
            "description": module.description,
            "default_enabled": module.default_enabled,
            "enabled": resolved[module.id],
            "sort_order": module.sort_order,
        }
        for module in UI_MODULES
    ]


def _groups() -> list[dict[str, Any]]:
    return [
        {
            "code": group["code"],
            "label": group["label"],
            "items": [m.id for m in UI_MODULES if m.group == group["code"]],
        }
        for group in UI_GROUPS
    ]


def config_payload(site: Site | None) -> dict[str, Any]:
    """Стабильная форма GET /api/ui/config (и базовая часть ответа PUT)."""
    resolved = resolve_modules(site)
    return {
        "version": CONFIG_VERSION,
        "catalog_version": CATALOG_VERSION,
        "site": None
        if site is None
        else {"id": site.id, "code": site.code, "name": site.name},
        "modules": resolved,
        "items": _catalog_items(resolved),
        "groups": _groups(),
        "has_overrides": has_overrides(site),
    }


# --- изменение конфигурации -------------------------------------------------


def validate_modules(modules: dict[str, bool]) -> None:
    """Неизвестный id модуля — 422 (никаких «тихих» лишних ключей в JSONB)."""
    unknown = sorted(mid for mid in modules if mid not in MODULES_BY_ID)
    if not unknown:
        return
    raise ApiError(
        422,
        "ui.unknown_module",
        "Неизвестные модули интерфейса: " + ", ".join(unknown),
        fields={f"modules.{mid}": "Неизвестный модуль" for mid in unknown},
        field_labels={f"modules.{mid}": "Модуль интерфейса" for mid in unknown},
    )


def _change_detail(changed: dict[str, dict[str, bool]]) -> str:
    parts = []
    for module in UI_MODULES:
        diff = changed.get(module.id)
        if diff is None:
            continue
        parts.append(f"{module.label} → {'включён' if diff['to'] else 'выключен'}")
    return "Изменены модули интерфейса: " + ", ".join(parts)


def apply_update(
    db: Session,
    *,
    modules: dict[str, bool],
    actor: Any = None,
    site_id: uuid.UUID | None = None,
) -> tuple[Site, dict[str, dict[str, bool]]]:
    """Сохранить флаги модулей. Возвращает площадку и diff ``{id: {from,to}}``.

    Идемпотентность: если итоговая конфигурация не отличается от текущей,
    ``ui_modules`` не перезаписывается и событие аудита не пишется (повторный
    PUT с теми же значениями не плодит записи в журнале).
    """
    validate_modules(modules)
    site = get_site(db, site_id)
    if site is None:
        raise ApiError(
            409,
            "ui.site_required",
            "Площадка не настроена: конфигурация интерфейса хранится на площадке",
        )

    before = resolve_modules(site)
    after = dict(before)
    after.update(modules)

    changed = {
        module.id: {"from": before[module.id], "to": after[module.id]}
        for module in UI_MODULES
        if before[module.id] != after[module.id]
    }
    if not changed:
        return site, {}

    # Храним полный resolved-снимок: так в БД видно ровно то, что отдаёт API.
    # Модуль, добавленный в каталог позже, в снимке отсутствует и получит
    # default_enabled=true при резолве.
    site.ui_modules = dict(after)
    db.commit()
    db.refresh(site)

    audit.add(
        "ui.config_updated",
        entity="ui_config",
        entity_id=site.id,
        detail=_change_detail(changed),
        payload={
            "site_id": str(site.id),
            "site_code": site.code,
            "changed": changed,
            "before": before,
            "after": after,
        },
        # В HTTP-запросе актор уже в контексте аудита (current_user); передаём
        # явно, чтобы событие сохраняло актора и при вызове сервиса вне запроса.
        actor_id=getattr(actor, "id", None),
        actor_tab_no=getattr(actor, "tab_no", None),
        actor_role=getattr(getattr(actor, "role", None), "code", None),
    )
    return site, changed
