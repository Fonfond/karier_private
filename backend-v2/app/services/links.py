"""Связи и линии: создание, правка, удаление, сериализация."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError, conflict, not_found
from app.models import Asset, AssetPort, Line, Link
from app.schemas.gis import (
    AssetRefOut,
    LineCreate,
    LineOut,
    LinkCreate,
    LinkOut,
    LinkUpdate,
    PortRefOut,
)
from app.services import audit, topology

#: Соответствие старого ``link_type`` универсальному ``link_kind`` (этап 4).
#: Кабельные виды (кабель, перемычка, шина, ВЛ) → cable; всё остальное → other.
LINK_KIND_BY_TYPE: dict[str, str] = {
    "cable": "cable",
    "jumper": "cable",
    "busbar": "cable",
    "overhead": "cable",
}


def derive_link_kind(link_type: str | None) -> str:
    """Вывести link_kind из старого link_type (backfill и умолчание API)."""
    normalized = (link_type or "").strip().lower()
    return LINK_KIND_BY_TYPE.get(normalized, "other")


def _asset_ref(port: AssetPort) -> AssetRefOut:
    asset = port.asset
    return AssetRefOut(
        id=asset.id,
        code=asset.code,
        name=asset.name,
        type_code=asset.asset_type.code if asset.asset_type else "",
        type_icon=asset.asset_type.icon if asset.asset_type else None,
        status=asset.status,
    )


def _port_ref(port: AssetPort) -> PortRefOut:
    return PortRefOut(
        id=port.id,
        code=port.code,
        name=port.name,
        kind=port.kind,
        voltage_kv=float(port.nominal_voltage_kv) if port.nominal_voltage_kv else None,
        schema_x=float(port.schema_x) if port.schema_x is not None else None,
        schema_y=float(port.schema_y) if port.schema_y is not None else None,
    )


def link_label(link: Link) -> str:
    if link.line is not None:
        return link.line.code
    if link.cable_mark:
        return link.cable_mark
    return f"{link.from_port.code}→{link.to_port.code}"


def line_out(line: Line, links_count: int = 0) -> LineOut:
    return LineOut(
        id=line.id,
        code=line.code,
        name=line.name,
        kind=line.kind,
        voltage_kv=float(line.voltage_kv) if line.voltage_kv else None,
        conductor_mark=line.conductor_mark,
        length_m=float(line.length_m) if line.length_m else None,
        state=line.state,
        links_count=links_count,
    )


def link_out(link: Link, warnings: list[str] | None = None) -> LinkOut:
    cable_asset = None
    if link.cable_asset_id is not None and link.cable_asset is not None:
        cable = link.cable_asset
        cable_asset = AssetRefOut(
            id=cable.id,
            code=cable.code,
            name=cable.name,
            type_code=cable.asset_type.code if cable.asset_type else "",
            type_icon=cable.asset_type.icon if cable.asset_type else None,
            status=cable.status,
        )
    return LinkOut(
        id=link.id,
        from_asset=_asset_ref(link.from_port),
        to_asset=_asset_ref(link.to_port),
        from_port=_port_ref(link.from_port),
        to_port=_port_ref(link.to_port),
        link_type=link.link_type,
        link_kind=link.link_kind or derive_link_kind(link.link_type),
        feed_role=link.feed_role,
        state=link.state,
        cable_mark=link.cable_mark,
        cable_no=link.cable_no,
        cable_status=link.cable_status,
        installed_on=link.installed_on,
        route_note=link.route_note,
        length_m=float(link.length_m) if link.length_m else None,
        cross_section_mm2=float(link.cross_section_mm2) if link.cross_section_mm2 else None,
        cores=link.cores,
        line=line_out(link.line) if link.line else None,
        cable_asset_id=link.cable_asset_id,
        cable_asset=cable_asset,
        label=link_label(link),
        version=link.version,
        warnings=warnings or [],
    )


# --- чтение ---------------------------------------------------------------

def list_links(
    db: Session,
    pit_id: uuid.UUID,
    *,
    asset_id: uuid.UUID | None = None,
    state: str | None = None,
    link_type: str | None = None,
    link_kind: str | None = None,
) -> list[Link]:
    stmt = select(Link).where(Link.pit_id == pit_id, Link.deleted_at.is_(None))
    if state:
        stmt = stmt.where(Link.state == state)
    if link_type:
        stmt = stmt.where(Link.link_type == link_type)
    if link_kind:
        stmt = stmt.where(Link.link_kind == link_kind)
    if asset_id is not None:
        from sqlalchemy import or_

        port_ids = select(AssetPort.id).where(AssetPort.asset_id == asset_id)
        stmt = stmt.where(
            or_(Link.from_port_id.in_(port_ids), Link.to_port_id.in_(port_ids))
        )
    return list(db.scalars(stmt.order_by(Link.created_at)).unique().all())


def get_link(db: Session, link_id: uuid.UUID) -> Link:
    link = db.get(Link, link_id)
    if link is None or link.deleted_at is not None:
        raise not_found("Связь не найдена")
    return link


def get_link_any(db: Session, link_id: uuid.UUID) -> Link:
    """Связь без фильтра архива — нужна для отмены удаления."""
    link = db.get(Link, link_id)
    if link is None:
        raise not_found("Связь не найдена")
    return link


def _get_port(db: Session, port_id: uuid.UUID, *, pit_id: uuid.UUID) -> AssetPort:
    """Порт для новой связи: чужой карьер — 404.

    Порт вложенной ячейки (block→cell, cell→cell) — обычный порт своего объекта,
    никаких ограничений по вложенности нет: связь строится по портам, а не по
    блокам, поэтому внешние порты ПС/БКРУ и порты их ячеек равноправны.
    """
    port = db.get(AssetPort, port_id)
    if port is None:
        raise not_found(f"Порт {port_id} не найден")
    asset = port.asset
    if asset is None or asset.pit_id != pit_id:
        raise not_found(f"Порт {port_id} не найден в этом карьере")
    return port


def ensure_ports_linkable(
    db: Session,
    pit_id: uuid.UUID,
    from_port_id: uuid.UUID,
    to_port_id: uuid.UUID,
) -> None:
    """Проверка портов для публичного ``POST /api/links`` (404/422).

    Порт архивного объекта вернул бы в граф «мёртвый» объект, поэтому публичный
    API отказывает 422 ``link.asset_archived``. Внутренние сервисные вызовы
    (перемычка, цепочка линии, MCP-инструмент) валидируют контекст сами и этот
    предпроверочный шаг не используют.
    """
    for port_id in (from_port_id, to_port_id):
        port = _get_port(db, port_id, pit_id=pit_id)
        asset = port.asset
        if asset is not None and asset.deleted_at is not None:
            raise ApiError(
                422,
                "link.asset_archived",
                f"Порт {port_id}: объект {asset.code} в архиве — "
                "восстановите объект перед созданием связи",
                fields={"from_port_id": "объект в архиве", "to_port_id": "объект в архиве"},
            )


# --- изменение ------------------------------------------------------------

def create_link(
    db: Session,
    pit_id: uuid.UUID,
    payload: LinkCreate,
    *,
    actor,
    commit: bool = True,
) -> LinkOut:
    """Создать связь. ``commit=False`` — для атомарных составных операций.

    Этап 4: ``link_kind`` — универсальный вид связи. Если клиент его не передал,
    значение выводится из старого ``link_type``, поэтому прежние вызовы API не
    меняют поведение, а ответ получает дополнительное поле.
    """
    from_port = _get_port(db, payload.from_port_id, pit_id=pit_id)
    to_port = _get_port(db, payload.to_port_id, pit_id=pit_id)
    link_kind = payload.link_kind or derive_link_kind(payload.link_type)

    warnings = topology.validate_new_link(
        db,
        from_port=from_port,
        to_port=to_port,
        link_type=payload.link_type,
        feed_role=payload.feed_role,
        link_kind=link_kind,
    )

    if payload.line_id is not None:
        line = db.get(Line, payload.line_id)
        if line is None or line.pit_id != pit_id:
            raise ApiError(400, "line.not_found", "Линия не найдена")

    link = Link(
        id=uuid.uuid4(),
        pit_id=pit_id,
        from_port_id=payload.from_port_id,
        to_port_id=payload.to_port_id,
        line_id=payload.line_id,
        link_type=payload.link_type,
        link_kind=link_kind,
        feed_role=payload.feed_role,
        state=payload.state,
        cable_mark=payload.cable_mark,
        cable_no=payload.cable_no,
        cable_status=payload.cable_status,
        installed_on=payload.installed_on,
        route_note=payload.route_note,
        length_m=payload.length_m,
        cross_section_mm2=payload.cross_section_mm2,
        cores=payload.cores,
        geometry=payload.geometry or [],
        attrs=payload.attrs or {},
        created_by=actor.id,
        updated_by=actor.id,
        version=1,
    )
    db.add(link)
    if commit:
        db.commit()
        db.refresh(link)
    else:
        db.flush()

    audit.add(
        "link.created",
        entity="link",
        entity_id=link.id,
        detail=(
            f"Связь {from_port.asset.code}:{from_port.code} → "
            f"{to_port.asset.code}:{to_port.code} "
            f"({payload.link_type}/{link_kind}, {payload.feed_role})"
        ),
        payload={
            "from_port_id": str(from_port.id),
            "to_port_id": str(to_port.id),
            "link_kind": link_kind,
        },
    )
    return link_out(link, warnings)


def update_link(db: Session, link: Link, payload: LinkUpdate, *, actor) -> LinkOut:
    if payload.expected_version is not None and payload.expected_version != link.version:
        raise conflict(
            f"Связь изменена другим пользователем (версия {link.version})", "conflict.version"
        )

    data = payload.model_dump(exclude_unset=True)
    data.pop("expected_version", None)
    # Явный null не должен обнулять NOT NULL-колонку; смена link_type без
    # link_kind пересчитывает универсальный вид связи.
    if data.get("link_kind") is None:
        data.pop("link_kind", None)
    if "link_type" in data and "link_kind" not in data:
        data["link_kind"] = derive_link_kind(data["link_type"])

    if "state" in data and data["state"] is not None:
        audit.add(
            "link.state_changed",
            entity="link",
            entity_id=link.id,
            detail=f"Связь {link_label(link)}: {link.state} → {data['state']}",
        )
    if "line_id" in data and data["line_id"] is not None:
        line = db.get(Line, data["line_id"])
        if line is None or line.pit_id != link.pit_id:
            raise ApiError(400, "line.not_found", "Линия не найдена")

    for field, value in data.items():
        setattr(link, field, value)
    link.updated_by = actor.id
    link.version = (link.version or 1) + 1
    db.commit()
    db.refresh(link)

    audit.add(
        "link.updated",
        entity="link",
        entity_id=link.id,
        detail=f"Изменена связь {link_label(link)}",
    )
    return link_out(link)


def delete_link(db: Session, link: Link, *, actor) -> None:
    label = link_label(link)
    link.deleted_at = func.now()
    link.deleted_by = actor.id
    link.version = (link.version or 1) + 1
    db.commit()
    audit.add("link.deleted", entity="link", entity_id=link.id, detail=f"Удалена связь {label}")


def restore_link(db: Session, link: Link, *, actor) -> LinkOut:
    """Вернуть связь из архива (отмена удаления).

    Восстановление возможно, только если оба объекта живы и пара портов снова
    свободна — иначе связь вернулась бы «в никуда» или создала дубль.
    """
    if link.deleted_at is None:
        raise conflict("Связь не в архиве", "link.not_archived")

    from_port = db.get(AssetPort, link.from_port_id)
    to_port = db.get(AssetPort, link.to_port_id)
    if from_port is None or to_port is None:
        raise conflict("Порты связи не найдены", "link.ports_missing")

    for port in (from_port, to_port):
        asset = db.get(Asset, port.asset_id)
        if asset is None or asset.deleted_at is not None:
            raise conflict("Объект связи находится в архиве", "link.asset_archived")

    duplicate = db.scalar(
        select(Link).where(
            Link.from_port_id == link.from_port_id,
            Link.to_port_id == link.to_port_id,
            Link.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise conflict("Такая связь уже существует", "link.duplicate")

    link.deleted_at = None
    link.deleted_by = None
    link.version = (link.version or 1) + 1
    db.commit()
    audit.add(
        "link.restored",
        entity="link",
        entity_id=link.id,
        detail=f"Восстановлена связь {link_label(link)}",
    )
    return link_out(link)


# --- линии ----------------------------------------------------------------

def create_line(db: Session, pit_id: uuid.UUID, payload: LineCreate, *, actor) -> LineOut:
    duplicate = db.scalar(
        select(Line).where(Line.pit_id == pit_id, Line.code == payload.code, Line.deleted_at.is_(None))
    )
    if duplicate is not None:
        raise conflict(f"Линия {payload.code} уже существует", "line.duplicate_code")

    line = Line(
        id=uuid.uuid4(),
        pit_id=pit_id,
        code=payload.code,
        name=payload.name,
        kind=payload.kind,
        voltage_kv=payload.voltage_kv,
        conductor_mark=payload.conductor_mark,
        length_m=payload.length_m,
        state="deenergized",
        status="in_service",
    )
    db.add(line)
    db.commit()
    audit.add("line.created", entity="line", entity_id=line.id, detail=f"Создана линия {line.code}")
    return line_out(line)


def list_lines(db: Session, pit_id: uuid.UUID) -> list[LineOut]:
    rows = db.execute(
        select(Line, func.count(Link.id))
        .outerjoin(Link, (Link.line_id == Line.id) & (Link.deleted_at.is_(None)))
        .where(Line.pit_id == pit_id, Line.deleted_at.is_(None))
        .group_by(Line.id)
        .order_by(Line.code)
    ).all()
    return [line_out(line, int(count)) for line, count in rows]
