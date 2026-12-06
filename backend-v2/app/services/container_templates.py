"""Универсальные контейнерные шаблоны (этап 4).

``gis.container_templates`` — единый источник правды для библиотеки блоков
схемы и составов комплектного оборудования. Старый ``GET /api/schema/blocks``
читает эту таблицу и отдаёт прежнюю форму ответа (см. ``schema_blocks.py``),
поэтому существующий UI библиотеки продолжает работать.

Два вида шаблонов:

* ``kind='schema_block'`` — блок схемы (``nodes``/``links``/``external_ports``),
  перенесён из ``gis.schema_blocks`` миграцией 0018;
* ``kind='equipment'`` — состав комплектного оборудования (БКРУ/ПС/КТП) в
  формате v2 из ``asset_types.composite_template``.

Валидация (create/patch): тип ребёнка существует в справочнике, количество
потомков 1…50 (0 допустимо только для КТП с вводным разъединителем), ссылки
на другие контейнерные шаблоны не образуют циклов. Создание экземпляра —
одна транзакция: ошибка на любом шаге не оставляет «полублоков».
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError, conflict, not_found
from app.models import AssetType, ContainerTemplate, Employee
from app.services import audit, composite, gis
from app.services import equipment_templates as templates
from app.services import schema_blocks as blocks_service

#: Допустимые значения ``kind`` (совпадают с CHECK в БД).
TEMPLATE_KINDS = ("schema_block", "equipment")
#: Границы количества потомков в одном шаблоне (этап 4).
MIN_CHILD_COUNT = 0
MAX_CHILD_COUNT = 50

#: Ключи template_json, значения которых — коды типов детей.
_TYPE_CODE_KEYS = ("type_code", "child_type_code")
#: Ключи template_json, значения которых — коды других контейнерных шаблонов.
_TEMPLATE_REF_KEYS = ("template_code", "container_template_code")


# --- разбор template_json ---------------------------------------------------


def _walk(value: Any):
    """Обойти вложенные dict/list: data-only JSON без побочных эффектов."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk(item)


def _type_codes(template_json: Any) -> set[str]:
    codes: set[str] = set()
    for item in _walk(template_json):
        for key in _TYPE_CODE_KEYS:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                codes.add(value.strip())
    return codes


def _template_refs(template_json: Any) -> set[str]:
    refs: set[str] = set()
    for item in _walk(template_json):
        for key in _TEMPLATE_REF_KEYS:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                refs.add(value.strip())
    return refs


def _has_disconnector(template_json: Any) -> bool:
    for item in _walk(template_json):
        if isinstance(item.get("disconnector"), dict):
            return True
        if item.get("profile") == templates.PROFILE_KTP:
            return True
    return False


def _counts(template_json: Any) -> list[int]:
    """Все явные количества детей: ``count`` ячейки и ``cells`` метаданных."""
    values: list[int] = []
    for item in _walk(template_json):
        raw = None
        if "count" in item:
            raw = item.get("count")
        elif isinstance(item.get("cells"), int):
            # метаданные v2-шаблона: {"version": 2, "cells": 6}
            raw = item.get("cells")
        if raw is None or isinstance(raw, bool):
            continue
        try:
            values.append(int(raw))
        except (TypeError, ValueError):
            values.append(-1)
    return values


def _raw_equipment_children(template_json: Any) -> int:
    """Число детей по сырому v2/v1-шаблону — без fallback parse_template.

    ``equipment_templates.parse_template`` для пустого v2-списка секций уходит в
    legacy-разбор и считает метаданные ячейкой; для валидации «0 допустим только
    для КТП» нужен точный сырой подсчёт.
    """
    if isinstance(template_json, dict):
        sections = template_json.get("sections")
        if isinstance(sections, list):
            total = 0
            for section in sections:
                if not isinstance(section, dict):
                    continue
                cells = section.get("cells")
                if isinstance(cells, list):
                    total += sum(
                        max(0, int(cell.get("count") or 1))
                        for cell in cells
                        if isinstance(cell, dict)
                    )
                elif isinstance(cells, int) and not isinstance(cells, bool):
                    total += max(0, cells)
            return total
        cells = template_json.get("cells")
        if isinstance(cells, list):
            return sum(
                max(0, int(cell.get("count") or 1))
                for cell in cells
                if isinstance(cell, dict)
            )
        if isinstance(cells, int) and not isinstance(cells, bool):
            return max(0, cells)
        return len(template_json.get("nodes") or [])

    total = 0
    has_structured = False
    for entry in template_json or []:
        if not isinstance(entry, dict):
            continue
        cells = entry.get("cells")
        if isinstance(cells, list):
            has_structured = True
            total += sum(
                max(0, int(cell.get("count") or 1))
                for cell in cells
                if isinstance(cell, dict)
            )
        elif isinstance(cells, int):
            # метаданные шаблона — не ребёнок
            has_structured = True
        elif "count" in entry:
            # legacy v1: [{"type_code": "cell", "count": 6}]
            has_structured = True
            total += max(0, int(entry.get("count") or 1))
    return total if has_structured else 0


def _child_count(template_json: Any, kind: str) -> int:
    if kind == "schema_block":
        nodes = (template_json or {}).get("nodes") if isinstance(template_json, dict) else None
        return len(nodes or [])
    return _raw_equipment_children(template_json)


def _ensure_no_cycles(
    db: Session, code: str | None, template_json: Any, *, current_id: uuid.UUID | None = None
) -> None:
    """Ссылки на другие контейнерные шаблоны не должны замыкаться в цикл."""
    refs = _template_refs(template_json)
    if not refs:
        return
    if code and code in refs:
        raise ApiError(
            422,
            "validation.failed",
            f"Шаблон «{code}» не может ссылаться сам на себя",
            fields={"template_json": "ссылка на собственный код"},
        )

    # Рёбра refs → собственные ссылки целевых шаблонов (по одному запросу).
    edge_map: dict[str, set[str]] = {}
    pending = list(refs)
    seen_codes: set[str] = set()
    while pending:
        next_code = pending.pop()
        if next_code in seen_codes:
            continue
        seen_codes.add(next_code)
        row = db.scalar(select(ContainerTemplate).where(ContainerTemplate.code == next_code))
        if row is None:
            raise ApiError(
                422,
                "validation.failed",
                f"Шаблон ссылается на несуществующий контейнер «{next_code}»",
                fields={"template_json": f"неизвестный шаблон: {next_code}"},
            )
        if current_id is not None and row.id == current_id:
            raise ApiError(
                422,
                "validation.failed",
                "Шаблон не может ссылаться сам на себя (в т.ч. через вложенность)",
                fields={"template_json": "циклическая ссылка"},
            )
        targets = _template_refs(row.template_json)
        edge_map[next_code] = targets
        pending.extend(targets)

    # DFS: есть ли путь от refs обратно к создаваемому/изменяемому коду.
    if not code:
        return
    stack = [(ref, {ref}) for ref in refs]
    while stack:
        node, path = stack.pop()
        for target in edge_map.get(node, set()):
            if target == code:
                raise ApiError(
                    422,
                    "validation.failed",
                    "Ссылки контейнерных шаблонов образуют цикл",
                    fields={"template_json": "циклическая вложенность шаблонов"},
                )
            if target not in path:
                stack.append((target, path | {target}))


def validate_template(
    db: Session,
    *,
    kind: str,
    template_json: Any,
    code: str | None = None,
    current_id: uuid.UUID | None = None,
) -> None:
    """Проверить состав шаблона: типы детей, количество 1…50, отсутствие циклов."""
    if kind not in TEMPLATE_KINDS:
        raise ApiError(
            422,
            "validation.failed",
            "Неизвестный вид контейнерного шаблона",
            fields={"kind": "Допустимо schema_block или equipment"},
        )
    if not isinstance(template_json, (dict, list)) or not template_json:
        raise ApiError(
            422,
            "validation.failed",
            "Шаблон пуст: задайте состав (секции/узлы) в template_json",
            fields={"template_json": "пустой шаблон"},
        )

    unknown: list[str] = []
    for type_code in sorted(_type_codes(template_json)):
        exists = db.scalar(select(AssetType.id).where(AssetType.code == type_code))
        if exists is None:
            unknown.append(type_code)
    if unknown:
        raise ApiError(
            422,
            "validation.failed",
            "Тип ребёнка не найден в справочнике: " + ", ".join(unknown),
            fields={"template_json": "неизвестные типы: " + ", ".join(unknown)},
        )

    allow_zero = _has_disconnector(template_json)
    for count in _counts(template_json):
        if count < MIN_CHILD_COUNT or count > MAX_CHILD_COUNT:
            raise ApiError(
                422,
                "validation.failed",
                f"Количество детей должно быть от {MIN_CHILD_COUNT} до {MAX_CHILD_COUNT}",
                fields={"template_json": "количество 0…50"},
            )
        if count == 0 and not allow_zero:
            raise ApiError(
                422,
                "validation.failed",
                "Ноль детей допустим только для КТП с вводным разъединителем",
                fields={"template_json": "0 — только для КТП"},
            )

    child_count = _child_count(template_json, kind)
    if child_count == 0 and not allow_zero:
        raise ApiError(
            422,
            "validation.failed",
            "Шаблон должен создавать хотя бы одного ребёнка (0 — только для КТП)",
            fields={"template_json": "нет детей"},
        )
    if child_count > MAX_CHILD_COUNT * 5:
        raise ApiError(
            422,
            "validation.failed",
            "Слишком много детей в одном шаблоне",
            fields={"template_json": f"не больше {MAX_CHILD_COUNT * 5}"},
        )

    _ensure_no_cycles(db, code, template_json, current_id=current_id)


# --- сериализация -----------------------------------------------------------


def template_out(row: ContainerTemplate) -> dict[str, Any]:
    template = row.template_json or {}
    parsed = templates.parse_template(template) if row.kind == "equipment" else None
    nodes = template.get("nodes") if isinstance(template, dict) else None
    roles = sorted(
        {str(node.get("role")) for node in (nodes or []) if isinstance(node, dict) and node.get("role")}
    )
    external_ports = (
        len(template.get("external_ports") or []) if isinstance(template, dict) else 0
    )
    if parsed is not None:
        children = len(templates.build_layout(parsed))
        disconnector = parsed.disconnector is not None
    else:
        children = len(nodes or [])
        disconnector = False
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "icon": row.icon,
        "kind": row.kind,
        "block_type": row.block_type,
        "parent_type_id": row.parent_type_id,
        "parent_type_code": row.parent_type.code if row.parent_type else None,
        "template_json": template,
        "is_active": bool(row.is_active),
        "sort": row.sort,
        "children_count": children,
        "external_ports": external_ports,
        "roles": roles,
        "has_disconnector": disconnector,
        "description": row.description,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def list_templates(
    db: Session, *, include_inactive: bool = False, kind: str | None = None
) -> list[ContainerTemplate]:
    stmt = select(ContainerTemplate).order_by(ContainerTemplate.sort, ContainerTemplate.name)
    if not include_inactive:
        stmt = stmt.where(ContainerTemplate.is_active.is_(True))
    if kind:
        stmt = stmt.where(ContainerTemplate.kind == kind)
    return list(db.scalars(stmt).all())


def get_template(db: Session, code: str) -> ContainerTemplate:
    row = db.scalar(select(ContainerTemplate).where(ContainerTemplate.code == code))
    if row is None:
        raise not_found("Контейнерный шаблон не найден")
    return row


def get_template_any(db: Session, template_id: uuid.UUID) -> ContainerTemplate:
    row = db.get(ContainerTemplate, template_id)
    if row is None:
        raise not_found("Контейнерный шаблон не найден")
    return row


# --- идемпотентный сидинг встроенных шаблонов --------------------------------


def seed_builtin_equipment_templates(db: Session) -> dict[str, Any]:
    """Добрать в ``gis.container_templates`` составы БКРУ/ПС/КТП для типов.

    Зачем: миграция 0018 создаёт встроенные шаблоны только для типов, которые
    уже есть на момент ``alembic upgrade``. На чистой БД (CI: migrations → seeds)
    ``asset_types`` появляются позже, поэтому миграция вставляет 0 шаблонов.
    Эта функция вызывается из seed-скриптов после создания типов и блоков.

    Идемпотентность и безопасность правок админа:
    * шаблон добавляется только если код ещё не занят — существующая запись
      (встроенная или кастомная) не перезаписывается и не оживляется;
    * содержимое — канонические v2-составы ``equipment_templates.builtin_template``
      (БКРУ ровно 6 ячеек, ПС 17 на секцию, КТП 0 + вводной разъединитель).
    """
    rows = list(
        db.scalars(
            select(AssetType)
            .where(AssetType.is_active.is_(True))
            .order_by(AssetType.sort_order, AssetType.code)
        ).all()
    )
    existing_codes = set(db.scalars(select(ContainerTemplate.code)).all())
    created: list[str] = []
    skipped: list[str] = []
    for asset_type in rows:
        profile = templates.profile_for_type(
            asset_type.code, asset_type.name, asset_type.equipment_class
        )
        if profile is None:
            continue
        code = (asset_type.code or "").strip().lower()
        if not code:
            continue
        if code in existing_codes:
            skipped.append(code)
            continue
        db.add(
            ContainerTemplate(
                id=uuid.uuid4(),
                code=code[:64],
                name=str(asset_type.name)[:128],
                icon=asset_type.icon or "▣",
                parent_type_id=asset_type.id,
                template_json=templates.builtin_template(profile),
                is_active=True,
                sort=50,
                kind="equipment",
                block_type="composite",
            )
        )
        existing_codes.add(code)
        created.append(code)
    if created:
        db.commit()
    return {
        "templates_created": len(created),
        "templates_existing": len(skipped),
        "templates_created_codes": ",".join(created),
    }


# --- CRUD -------------------------------------------------------------------


def _unique_code(db: Session, base: str, *, current_id: uuid.UUID | None = None) -> str:
    candidate = base[:64]
    index = 2
    while True:
        row = db.scalar(
            select(ContainerTemplate).where(ContainerTemplate.code == candidate)
        )
        if row is None or (current_id is not None and row.id == current_id):
            return candidate
        suffix = f"_{index}"
        candidate = f"{base[: 64 - len(suffix)]}{suffix}"
        index += 1


def create_template(db: Session, payload: Any, *, actor: Employee) -> ContainerTemplate:
    data = payload.model_dump() if hasattr(payload, "model_dump") else dict(payload)
    kind = data.get("kind") or "equipment"
    code = (data.get("code") or "").strip().lower()
    if code:
        if db.scalar(select(ContainerTemplate).where(ContainerTemplate.code == code)):
            raise conflict(f"Шаблон {code} уже существует", "container_template.duplicate_code")
    else:
        code = _unique_code(db, gis.slug_from_name(data["name"]))

    parent_type_id = data.get("parent_type_id")
    if parent_type_id is not None and db.get(AssetType, parent_type_id) is None:
        raise ApiError(
            400,
            "container_template.parent_not_found",
            "Родительский тип не найден",
            fields={"parent_type_id": "тип не найден"},
        )
    if kind == "equipment" and parent_type_id is None:
        raise ApiError(
            422,
            "validation.failed",
            "Для шаблона оборудования нужен родительский тип",
            fields={"parent_type_id": "обязателен для equipment"},
        )

    block_type = data.get("block_type") or ("composite" if kind == "schema_block" else None)
    template_json = data.get("template_json") or {}
    validate_template(db, kind=kind, template_json=template_json, code=code)

    row = ContainerTemplate(
        id=uuid.uuid4(),
        code=code,
        name=str(data["name"]).strip()[:128],
        icon=data.get("icon") or "▣",
        parent_type_id=parent_type_id,
        template_json=template_json,
        is_active=bool(data.get("is_active", True)),
        sort=int(data.get("sort") or 100),
        kind=kind,
        block_type=block_type,
        description=data.get("description"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit.add(
        "container_template.created",
        entity="container_template",
        entity_id=row.id,
        detail=f"Создан контейнерный шаблон «{row.name}» ({row.code})",
        payload={"kind": row.kind, "children": template_out(row)["children_count"]},
    )
    return row


def update_template(db: Session, row: ContainerTemplate, payload: Any, *, actor: Employee) -> ContainerTemplate:
    data = payload.model_dump(exclude_unset=True) if hasattr(payload, "model_dump") else dict(payload)

    if "code" in data:
        code = (data.pop("code") or "").strip().lower()
        if not code:
            data.pop("code", None)
        elif code != row.code:
            duplicate = db.scalar(
                select(ContainerTemplate).where(
                    ContainerTemplate.code == code, ContainerTemplate.id != row.id
                )
            )
            if duplicate is not None:
                raise conflict(f"Шаблон {code} уже существует", "container_template.duplicate_code")
            row.code = code

    if "parent_type_id" in data:
        parent_type_id = data.pop("parent_type_id")
        if parent_type_id is not None and db.get(AssetType, parent_type_id) is None:
            raise ApiError(
                400,
                "container_template.parent_not_found",
                "Родительский тип не найден",
                fields={"parent_type_id": "тип не найден"},
            )
        row.parent_type_id = parent_type_id

    kind = data.get("kind", row.kind)
    parent_type_id = data.get("parent_type_id", row.parent_type_id)
    if kind == "equipment" and parent_type_id is None:
        raise ApiError(
            422,
            "validation.failed",
            "Для шаблона оборудования нужен родительский тип",
            fields={"parent_type_id": "обязателен для equipment"},
        )
    template_json = data.get("template_json", row.template_json)
    validate_template(
        db, kind=kind, template_json=template_json, code=row.code, current_id=row.id
    )

    for field in (
        "name",
        "icon",
        "template_json",
        "is_active",
        "sort",
        "kind",
        "block_type",
        "description",
    ):
        if field in data and data[field] is not None:
            setattr(row, field, data[field])

    db.commit()
    db.refresh(row)
    audit.add(
        "container_template.updated",
        entity="container_template",
        entity_id=row.id,
        detail=f"Изменён контейнерный шаблон «{row.name}» ({row.code})",
    )
    return row


def deactivate_template(db: Session, row: ContainerTemplate, *, actor: Employee) -> ContainerTemplate:
    row.is_active = False
    db.commit()
    db.refresh(row)
    audit.add(
        "container_template.deactivated",
        entity="container_template",
        entity_id=row.id,
        detail=f"Шаблон «{row.name}» ({row.code}) переведён в архив",
    )
    return row


# --- установка на схему -----------------------------------------------------


def instantiate(
    db: Session,
    row: ContainerTemplate,
    actor: Employee,
    *,
    x: float,
    y: float,
    name: str | None = None,
    cells_per_section: int | None = None,
) -> dict[str, Any]:
    """Атомарно создать родителя и всех детей по контейнерному шаблону."""
    if not row.is_active:
        raise conflict("Шаблон в архиве — восстановите его перед установкой", "container_template.inactive")
    if row.parent_type is None:
        raise ApiError(
            400,
            "container_template.no_type",
            "У шаблона не задан родительский тип объекта",
        )

    if row.kind == "equipment":
        try:
            result = composite.compose(
                db,
                actor,
                type_code=row.parent_type.code,
                name=name,
                x=x,
                y=y,
                cells_per_section=cells_per_section,
                template_json=row.template_json,
            )
        except Exception:
            db.rollback()
            raise
        parent = result["parent"]
        children = list(result["cells"])
        if result["disconnector"] is not None:
            children.append(result["disconnector"])
        audit.add(
            "container_template.instantiated",
            entity="asset",
            entity_id=parent.id,
            detail=(
                f"По шаблону «{row.name}» создан блок {parent.code}: "
                f"детей {len(children)}"
            ),
            payload={"template_code": row.code, "children": len(children)},
        )
        return {
            "asset_id": parent.id,
            "code": parent.code,
            "name": parent.name,
            "template_code": row.code,
            "kind": row.kind,
            "parent_type_code": parent.asset_type.code if parent.asset_type else None,
            "children": len(children),
            "child_ids": [child.id for child in children],
            "disconnector_id": (
                result["disconnector"].id if result["disconnector"] is not None else None
            ),
        }

    result = blocks_service.instantiate(db, row, actor, x=x, y=y, name=name)
    parent_id = uuid.UUID(result["asset_id"])
    from app.models import Asset  # локально: без цикла импорта моделей

    child_rows = list(
        db.scalars(
            select(Asset).where(Asset.schema_block_id == parent_id, Asset.deleted_at.is_(None))
        ).all()
    )
    audit.add(
        "container_template.instantiated",
        entity="asset",
        entity_id=parent_id,
        detail=f"По шаблону «{row.name}» создан блок {result['code']}",
        payload={"template_code": row.code, "children": len(child_rows)},
    )
    return {
        "asset_id": parent_id,
        "code": result["code"],
        "name": name or row.name,
        "template_code": row.code,
        "kind": row.kind,
        "parent_type_code": row.parent_type.code if row.parent_type else None,
        "children": len(child_rows),
        "child_ids": [child.id for child in child_rows],
        "disconnector_id": None,
    }
