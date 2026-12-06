"""ГИС-реестр, топология, переключения и однолинейная схема."""

from __future__ import annotations

import uuid as uuidlib
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_admin, require_permission
from app.core.errors import not_found
from app.db.session import get_db
from app.models import Asset, AssetPort, AssetType, Employee, Line, Link
from app.schemas.equipment import ToggleIn, ToggleOut
from app.schemas.gis import (
    AssetCreate,
    AssetGroupIn,
    CompositeAttachIn,
    CompositeOut,
    CompositePlaceIn,
    AssetGroupOut,
    MaintenanceIn,
    MaintenanceOut,
    PolesGenerateIn,
    PolesRenumberChainIn,
    PolesRenumberIn,
    PolesResultOut,
    AssetListOut,
    AssetOut,
    AssetTypeCreate,
    AssetTypeFieldOut,
    AssetTypeOut,
    AssetTypeUpdate,
    AssetUpdate,
    ChildAssetOut,
    GraphBlockChildOut,
    GraphJumperOut,
    GraphBlockOut,
    GraphEdgeOut,
    GraphNodeOut,
    LineCreate,
    LineOut,
    LinkCreate,
    LinkListOut,
    LinkOut,
    LinkUpdate,
    MapLayerOut,
    PortRefOut,
    PowerPathNode,
    PowerPathOut,
    SchemaFrameIn,
    SchemaFrameOut,
    SchemaLayoutIn,
    SchemaLayoutOut,
    SiteListOut,
    SiteOut,
    SiteUpdate,
    SnapshotCreate,
    SnapshotListOut,
    SnapshotOut,
    StateChangeIn,
    StateChangeOut,
    TopologyGraphOut,
    TopologyIssueOut,
)
from app.services import audit, documents as documents_service, gis
from app.services import asset_fields
from app.services import groups as groups_service
from app.services import composite as composite_service
from app.services import maintenance as maintenance_service
from app.services import poles as poles_service
from app.services import links as links_service
from app.services import state as state_service
from app.services import schema_pdf as schema_pdf_service
from app.services import schema_graph
from app.services import schema_snapshots as snapshots_service
from app.services import topology

router = APIRouter(tags=["gis"])


# --- площадки (этап 4: sites вместо pits) ----------------------------------

@router.get("/site", response_model=SiteOut, summary="Текущая площадка (карьер/завод/цех)")
def get_site(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> SiteOut:
    """Новый универсальный путь. Старые ответы объектов по-прежнему содержат pit_id."""
    return gis.site_out(gis.get_site(db))


@router.get("/sites", response_model=SiteListOut, summary="Список площадок")
def list_sites(
    include_inactive: bool = Query(default=False, description="Показать и архивные площадки"),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> SiteListOut:
    return gis.sites_out(db, include_inactive=include_inactive)


@router.patch("/site", response_model=SiteOut, summary="Изменить площадку (админ)")
def patch_site(
    payload: SiteUpdate,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SiteOut:
    site = gis.get_site(db)
    updated = gis.update_site(db, site, payload)
    audit.add(
        "site.updated",
        entity="site",
        entity_id=updated.id,
        detail=f"Изменена площадка {updated.code}: {updated.name} ({updated.site_type})",
        payload={"site_type": updated.site_type, "name": updated.name},
    )
    return gis.site_out(updated)


# --- типы объектов ---------------------------------------------------------

@router.get("/asset-types", response_model=list[AssetTypeOut], summary="Справочник типов")
def list_asset_types(
    include_inactive: bool = Query(default=False, description="Показать и архивные типы"),
    with_fields: bool = Query(
        default=False,
        description="Отдать поля паспорта типа (динамическая форма реестра, ?with_fields=1)",
    ),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AssetTypeOut]:
    return [
        AssetTypeOut(**gis.type_out(db, item, with_fields=with_fields))
        for item in gis.list_types(db, include_inactive=include_inactive)
    ]


@router.get(
    "/asset-types/{type_id}/fields",
    response_model=list[AssetTypeFieldOut],
    summary="Поля типа оборудования (динамическая форма)",
)
def list_asset_type_fields(
    type_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AssetTypeFieldOut]:
    asset_type = db.get(AssetType, type_id)
    if asset_type is None:
        raise not_found("Тип не найден")
    return asset_fields.public_fields(asset_type)


@router.post(
    "/asset-types", response_model=AssetTypeOut, status_code=201, summary="Добавить тип (админ)"
)
def create_asset_type(
    payload: AssetTypeCreate,
    admin: Employee = Depends(require_permission("settings.edit")),
    db: Session = Depends(get_db),
) -> AssetTypeOut:
    asset_type = gis.create_type(db, payload)
    audit.add(
        "asset_type.created",
        entity="asset_type",
        entity_id=asset_type.id,
        detail=f"Добавлен тип {asset_type.code}",
        payload={"code": asset_type.code, "category": asset_type.category},
    )
    return AssetTypeOut(**gis.type_out(db, asset_type, with_fields=True))


@router.patch(
    "/asset-types/{type_id}", response_model=AssetTypeOut, summary="Изменить тип (админ)"
)
def patch_asset_type(
    type_id: uuidlib.UUID,
    payload: AssetTypeUpdate,
    _: Employee = Depends(require_permission("settings.edit")),
    db: Session = Depends(get_db),
) -> AssetTypeOut:
    asset_type = db.get(AssetType, type_id)
    if asset_type is None:
        raise not_found("Тип не найден")
    updated = gis.update_type(db, asset_type, payload)
    audit.add(
        "asset_type.updated", entity="asset_type", entity_id=updated.id, detail=f"Изменён тип {updated.code}"
    )
    return AssetTypeOut(**gis.type_out(db, updated, with_fields=True))


@router.delete("/asset-types/{type_id}", response_model=AssetTypeOut, summary="Архивировать тип (админ)")
def delete_asset_type(
    type_id: uuidlib.UUID,
    _: Employee = Depends(require_permission("settings.edit")),
    db: Session = Depends(get_db),
) -> AssetTypeOut:
    asset_type = db.get(AssetType, type_id)
    if asset_type is None:
        raise not_found("Тип не найден")
    gis.deactivate_type(db, asset_type)
    audit.add(
        "asset_type.deactivated",
        entity="asset_type",
        entity_id=asset_type.id,
        detail=f"Тип {asset_type.code} переведён в архив",
    )
    return AssetTypeOut(**gis.type_out(db, asset_type))


# --- объекты ---------------------------------------------------------------

@router.get("/assets", response_model=AssetListOut, summary="Список объектов")
def list_assets(
    q: str | None = Query(default=None, max_length=128),
    type_code: str | None = Query(default=None, max_length=48),
    status: str | None = Query(default=None, max_length=24),
    is_mobile: bool | None = Query(default=None),
    parent_id: uuidlib.UUID | None = Query(default=None),
    line_id: uuidlib.UUID | None = Query(
        default=None, description="Фидер: id линии из /api/lines (gis.lines)"
    ),
    feeder: str | None = Query(
        default=None, max_length=64, description="Фидер: код линии, например «ф.21К»"
    ),
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> AssetListOut:
    pit = gis.get_pit(db)
    view = topology.feeder_view(db, pit.id)
    line = topology.resolve_feeder(view, line_id=line_id, feeder=feeder)
    filtered = line_id is not None or feeder is not None
    if filtered and line is None:
        # неизвестный фидер — пустой список (не 404), чтобы фильтр был безопасен для UI
        return AssetListOut(items=[], total=0, feeder=None)
    rows, total = gis.list_assets(
        db,
        pit_id=pit.id,
        q=q,
        type_code=type_code,
        status=status,
        is_mobile=is_mobile,
        parent_id=parent_id,
        feeder_ids=view.ids_by_line.get(line.id) if line is not None else None,
        limit=limit,
        offset=offset,
    )
    return AssetListOut(
        items=[gis.asset_brief(a, feeders=view.refs_by_asset.get(a.id, [])) for a in rows],
        total=total,
        feeder=view.ref(line),
    )


@router.post("/assets", response_model=AssetOut, status_code=201, summary="Создать объект")
def create_asset(
    payload: AssetCreate,
    user: Employee = Depends(require_permission("asset.create")),
    db: Session = Depends(get_db),
) -> AssetOut:
    asset = gis.create_asset(db, payload, actor=user)
    audit.add(
        "asset.created",
        entity="asset",
        entity_id=asset.id,
        detail=f"Создан объект {asset.code} ({asset.name})",
        payload={
            "code": asset.code,
            "type": asset.asset_type.code,
            "x": float(asset.x) if asset.x is not None else None,
            "y": float(asset.y) if asset.y is not None else None,
        },
    )
    return gis.asset_full(
        asset, feeders=topology.feeder_view(db, asset.pit_id).refs_by_asset.get(asset.id, [])
    )


@router.get("/assets/{asset_id}", response_model=AssetOut, summary="Карточка объекта")
def get_asset(
    asset_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> AssetOut:
    asset = gis.get_asset(db, asset_id)
    return gis.asset_full(
        asset, feeders=topology.feeder_view(db, asset.pit_id).refs_by_asset.get(asset.id, [])
    )


@router.get(
    "/assets/{asset_id}/children",
    response_model=list[ChildAssetOut],
    summary="Внутренняя структура: секции, ячейки",
)
def asset_children(
    asset_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ChildAssetOut]:
    gis.get_asset(db, asset_id)
    energization = topology.energize(db, gis.get_pit(db).id)
    rows = db.scalars(
        select(Asset)
        .where(Asset.parent_asset_id == asset_id, Asset.deleted_at.is_(None))
        .order_by(Asset.code)
    ).unique().all()
    return [
        ChildAssetOut(
            id=child.id,
            code=child.code,
            name=child.name,
            type_code=child.asset_type.code,
            type_icon=child.asset_type.icon,
            type_name=child.asset_type.name,
            status=child.status,
            grounded=child.grounded,
            energized=child.id in energization.energized,
            ports=[
                PortRefOut(
                    id=p.id,
                    code=p.code,
                    name=p.name,
                    kind=p.kind,
                    voltage_kv=float(p.nominal_voltage_kv) if p.nominal_voltage_kv else None,
                )
                for p in child.ports
            ],
        )
        for child in rows
    ]


@router.patch("/assets/{asset_id}", response_model=AssetOut, summary="Изменить объект")
def patch_asset(
    asset_id: uuidlib.UUID,
    payload: AssetUpdate,
    user: Employee = Depends(require_permission("asset.create")),
    db: Session = Depends(get_db),
) -> AssetOut:
    asset = gis.get_asset(db, asset_id)
    before = {
        "name": asset.name,
        "status": asset.status,
        "x": float(asset.x) if asset.x is not None else None,
        "y": float(asset.y) if asset.y is not None else None,
        "version": asset.version,
    }
    updated = gis.update_asset(db, asset, payload, actor=user)
    audit.add(
        "asset.updated",
        entity="asset",
        entity_id=updated.id,
        detail=f"Изменён объект {updated.code}",
        payload={"before": before, "changes": payload.model_dump(exclude_unset=True, mode="json")},
    )
    return gis.asset_full(
        updated, feeders=topology.feeder_view(db, updated.pit_id).refs_by_asset.get(updated.id, [])
    )


@router.post(
    "/assets/{asset_id}/state",
    response_model=StateChangeOut,
    summary="Переключение: статус и заземление",
)
def change_asset_state(
    asset_id: uuidlib.UUID,
    payload: StateChangeIn,
    user: Employee = Depends(require_permission("asset.status.edit")),
    db: Session = Depends(get_db),
) -> StateChangeOut:
    asset = gis.get_asset(db, asset_id)
    result = state_service.change_state(
        db,
        asset,
        status=payload.status,
        grounded=payload.grounded,
        reason=payload.reason,
        actor=user,
    )
    updated = gis.get_asset(db, asset.id)
    return StateChangeOut(
        asset=gis.asset_full(
            updated,
            feeders=topology.feeder_view(db, updated.pit_id).refs_by_asset.get(updated.id, []),
        ),
        energization_changed=result["energization_changed"],
        affected_assets=result["affected_assets"],
        switching_op_id=result["switching_op_id"],
    )


@router.post(
    "/assets/{asset_id}/toggle",
    response_model=ToggleOut,
    summary="Включить/отключить ячейку или разъединитель (этап 2)",
)
def toggle_asset(
    asset_id: uuidlib.UUID,
    payload: ToggleIn | None = None,
    user: Employee = Depends(require_permission("asset.status.edit")),
    db: Session = Depends(get_db),
) -> ToggleOut:
    """Кнопка «Включить/Отключить»: меняет status on/off, отдаёт напряжение.

    Принимает ``{"state": "on"|"off"}`` (необязательно) и ``reason``; без тела
    просто переключает состояние. Право — ``asset.status.edit`` (у viewer его
    нет → 403). Пишет ``audit.audit_log`` (actor, from_state → to_state) и
    запись в журнал переключений ``gis.switching_ops``.
    """
    asset = gis.get_asset(db, asset_id)
    data = payload or ToggleIn()
    result = state_service.toggle_asset(
        db, asset, state=data.state, reason=data.reason, actor=user
    )
    updated = result["asset"]
    return ToggleOut(
        asset_id=updated.id,
        code=updated.code,
        name=updated.name,
        cell_kind=updated.cell_kind,
        status=updated.status,
        previous_status=result["previous_status"],
        changed=result["changed"],
        grounded=result["grounded"],
        energized=result["energized"],
        voltage_kv=result["voltage_kv"],
        nominal_voltage_kv=result["nominal_voltage_kv"],
        topology_energized=result["topology_energized"],
    )


@router.delete("/assets/{asset_id}", summary="Удалить объект (мягко)")
def delete_asset(
    asset_id: uuidlib.UUID,
    user: Employee = Depends(require_permission("asset.delete")),
    db: Session = Depends(get_db),
) -> dict:
    asset = gis.get_asset(db, asset_id)
    code, name = asset.code, asset.name
    gis.soft_delete(db, asset, actor=user)
    audit.add(
        "asset.deleted", entity="asset", entity_id=asset_id, detail=f"Удалён объект {code} ({name})"
    )
    return {"message": "Объект удалён", "id": str(asset_id)}


@router.post(
    "/assets/{asset_id}/restore",
    response_model=AssetOut,
    summary="Вернуть объект из архива (отмена удаления)",
)
def restore_asset(
    asset_id: uuidlib.UUID,
    user: Employee = Depends(require_permission("asset.delete")),
    db: Session = Depends(get_db),
) -> AssetOut:
    asset = gis.get_archived_asset(db, asset_id)
    gis.restore_asset(db, asset, actor=user)
    audit.add(
        "asset.restored",
        entity="asset",
        entity_id=asset_id,
        detail=f"Возвращён из архива объект {asset.code} ({asset.name})",
    )
    return gis.asset_full(
        asset, feeders=topology.feeder_view(db, asset.pit_id).refs_by_asset.get(asset.id, [])
    )


# --- путь питания ----------------------------------------------------------

def _path_node(node: dict, role: str) -> PowerPathNode:
    asset = node["asset"]
    link: Link | None = node.get("link")
    return PowerPathNode(
        id=asset.id,
        code=asset.code,
        name=asset.name,
        type_code=asset.asset_type.code if asset.asset_type else None,
        type_name=asset.asset_type.name if asset.asset_type else None,
        type_icon=asset.asset_type.icon if asset.asset_type else None,
        role=role,
        link_id=link.id if link else None,
        link_label=links_service.link_label(link) if link else None,
        link_state=link.state if link else None,
    )


@router.get(
    "/assets/{asset_id}/power-path",
    response_model=PowerPathOut,
    summary="Путь питания по графу связей",
)
def asset_power_path(
    asset_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> PowerPathOut:
    asset = gis.get_asset(db, asset_id)
    data = topology.power_path(db, asset)

    chain: list[PowerPathNode] = []
    nodes = data["nodes"]
    for index, node in enumerate(nodes):
        if index == 0:
            role = "source"
        elif index == len(nodes) - 1:
            role = "asset"
        else:
            role = "feed"
        chain.append(_path_node(node, role))

    source_asset = data["source"]
    source = None
    if source_asset is not None:
        source = PowerPathNode(
            id=source_asset.id,
            code=source_asset.code,
            name=source_asset.name,
            type_code=source_asset.asset_type.code if source_asset.asset_type else None,
            type_name=source_asset.asset_type.name if source_asset.asset_type else None,
            type_icon=source_asset.asset_type.icon if source_asset.asset_type else None,
            role="source",
        )

    return PowerPathOut(
        asset_id=asset.id,
        asset_name=asset.name,
        energized=data["energized"],
        source=source,
        chain=chain,
        reason=data["reason"],
        note="Расчёт по графу связей: обход от включённых источников по включённым связям и объектам.",
    )


# --- связи -----------------------------------------------------------------

@router.get("/links", response_model=LinkListOut, summary="Список связей")
def list_links(
    asset_id: uuidlib.UUID | None = Query(default=None),
    state: str | None = Query(default=None, max_length=16),
    link_type: str | None = Query(default=None, max_length=16),
    link_kind: str | None = Query(
        default=None,
        pattern="^(cable|pipe|air|signal|other)$",
        description="Универсальный вид связи (этап 4)",
    ),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> LinkListOut:
    pit = gis.get_pit(db)
    rows = links_service.list_links(
        db, pit.id, asset_id=asset_id, state=state, link_type=link_type, link_kind=link_kind
    )
    return LinkListOut(items=[links_service.link_out(link) for link in rows], total=len(rows))


@router.post("/links", response_model=LinkOut, status_code=201, summary="Создать связь")
def create_link(
    payload: LinkCreate,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> LinkOut:
    pit = gis.get_pit(db)
    # Этап 3: связь строится по портам, поэтому порты вложенных ячеек
    # (block→cell, cell→cell) допустимы наравне с block→block. Чужие порты —
    # 404, порты архивных объектов — 422 (см. docs/team/35a-db-interactivity.md).
    links_service.ensure_ports_linkable(db, pit.id, payload.from_port_id, payload.to_port_id)
    return links_service.create_link(db, pit.id, payload, actor=user)


@router.patch("/links/{link_id}", response_model=LinkOut, summary="Изменить связь")
def patch_link(
    link_id: uuidlib.UUID,
    payload: LinkUpdate,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> LinkOut:
    link = links_service.get_link(db, link_id)
    return links_service.update_link(db, link, payload, actor=user)


@router.post("/links/{link_id}/state", response_model=LinkOut, summary="Переключить связь")
def switch_link(
    link_id: uuidlib.UUID,
    payload: dict[str, Any],
    user: Employee = Depends(require_permission("asset.status.edit")),
    db: Session = Depends(get_db),
) -> LinkOut:
    link = links_service.get_link(db, link_id)
    updated = state_service.set_link_state(
        db, link, str(payload.get("state", "open")), actor=user, reason=payload.get("reason")
    )
    return links_service.link_out(updated)


@router.delete("/links/{link_id}", summary="Удалить связь")
def delete_link(
    link_id: uuidlib.UUID,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> dict:
    link = links_service.get_link(db, link_id)
    links_service.delete_link(db, link, actor=user)
    return {"message": "Связь удалена", "id": str(link_id)}


@router.post(
    "/links/{link_id}/restore",
    response_model=LinkOut,
    summary="Вернуть связь из архива (отмена удаления)",
)
def restore_link(
    link_id: uuidlib.UUID,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> LinkOut:
    link = links_service.get_link_any(db, link_id)
    return links_service.restore_link(db, link, actor=user)


# --- линии -----------------------------------------------------------------

@router.get("/lines", response_model=list[LineOut], summary="Линии (фидеры)")
def list_lines(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[LineOut]:
    pit = gis.get_pit(db)
    return links_service.list_lines(db, pit.id)


@router.post("/lines", response_model=LineOut, status_code=201, summary="Создать линию")
def create_line(
    payload: LineCreate,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> LineOut:
    pit = gis.get_pit(db)
    return links_service.create_line(db, pit.id, payload, actor=user)


# --- схема и проверки ------------------------------------------------------

@router.get("/topology/graph", response_model=TopologyGraphOut, summary="Граф для схемы")
def topology_graph(
    line_id: uuidlib.UUID | None = Query(
        default=None, description="Фидер: id линии из /api/lines (gis.lines)"
    ),
    feeder: str | None = Query(
        default=None, max_length=64, description="Фидер: код линии, например «ф.21К»"
    ),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> TopologyGraphOut:
    """Живая схема. Сборка вынесена в сервис: тот же слепок делает снимок.

    С `line_id`/`feeder` граф ограничен объектами одного фидера — объекты второго
    карьера (другой фидер от той же ПС 35-6) в ответ не попадают. Блок остаётся,
    если в фидер входит хотя бы одна его ячейка.
    """
    pit = gis.get_pit(db)
    graph = schema_graph.build_graph_out(db, pit)
    view = topology.feeder_view(db, pit.id)
    line = topology.resolve_feeder(view, line_id=line_id, feeder=feeder)
    filtered = line_id is not None or feeder is not None

    if filtered and line is None:
        # неизвестный фидер — пустой граф (не 404), чтобы фильтр был безопасен для UI
        return TopologyGraphOut(nodes=[], edges=[], blocks=[], feeder=None)

    if line is None:
        # без фильтра поведение прежнее, но узлы получают признак фидера для группировки
        nodes = [
            node.model_copy(update={"feeders": view.refs_by_asset.get(node.id, [])})
            for node in graph.nodes
        ]
        return TopologyGraphOut(nodes=nodes, edges=graph.edges, blocks=graph.blocks)

    allowed = set(view.ids_by_line.get(line.id, set()))
    for block in graph.blocks:
        if block.asset_id in allowed:
            continue
        if any(child.id in allowed for child in block.children):
            allowed.add(block.asset_id)  # блок показываем, если в фидере его ячейка

    return TopologyGraphOut(
        nodes=[
            node.model_copy(update={"feeders": view.refs_by_asset.get(node.id, [])})
            for node in graph.nodes
            if node.id in allowed
        ],
        edges=[
            edge
            for edge in graph.edges
            if edge.from_asset_id in allowed and edge.to_asset_id in allowed
        ],
        blocks=[block for block in graph.blocks if block.asset_id in allowed],
        feeder=view.ref(line),
    )


# --- снимки схемы (Q-6: черновик и публикация) ------------------------------

@router.get(
    "/topology/snapshots",
    response_model=SnapshotListOut,
    summary="Снимки схемы (черновики и опубликованные версии)",
)
def list_schema_snapshots(
    status: str | None = Query(default=None, pattern="^(draft|published)$"),
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> SnapshotListOut:
    pit = gis.get_pit(db)
    rows = snapshots_service.list_snapshots(db, pit, status=status)
    return SnapshotListOut(
        items=[snapshots_service.to_brief(db, row) for row in rows],
        total=len(rows),
        published_id=snapshots_service.latest_published_id(db, pit),
    )


@router.post(
    "/topology/snapshots",
    response_model=SnapshotOut,
    status_code=201,
    summary="Зафиксировать текущее состояние схемы (снимок-черновик)",
)
def create_schema_snapshot(
    payload: SnapshotCreate,
    user: Employee = Depends(require_permission("topology.edit")),
    db: Session = Depends(get_db),
) -> SnapshotOut:
    pit = gis.get_pit(db)
    snapshot = snapshots_service.create_snapshot(db, pit, payload, actor=user)
    return snapshots_service.to_full(db, snapshot)


@router.get(
    "/topology/snapshots/{snapshot_id}",
    response_model=SnapshotOut,
    summary="Снимок схемы: слепок на дату",
)
def get_schema_snapshot(
    snapshot_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> SnapshotOut:
    pit = gis.get_pit(db)
    snapshot = snapshots_service.get_snapshot(db, pit, snapshot_id)
    return snapshots_service.to_full(db, snapshot)


@router.post(
    "/topology/snapshots/{snapshot_id}/publish",
    response_model=SnapshotOut,
    summary="Опубликовать снимок схемы (только администратор)",
)
def publish_schema_snapshot(
    snapshot_id: uuidlib.UUID,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SnapshotOut:
    pit = gis.get_pit(db)
    snapshot = snapshots_service.get_snapshot(db, pit, snapshot_id)
    published = snapshots_service.publish_snapshot(db, snapshot, actor=admin)
    return snapshots_service.to_full(db, published)


@router.put(
    "/topology/layout",
    response_model=SchemaLayoutOut,
    summary="Сохранить ручную раскладку схемы (только админ)",
)
def save_schema_layout(
    payload: SchemaLayoutIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchemaLayoutOut:
    pit = gis.get_pit(db)
    result = gis.set_schema_layout(
        db,
        pit.id,
        [item.model_dump() for item in payload.items],
        admin,
        ports=[item.model_dump() for item in payload.ports],
    )
    return SchemaLayoutOut(**result)


@router.get("/topology/frame", response_model=SchemaFrameOut, summary="Рамка и штамп схемы")
def get_schema_frame(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> SchemaFrameOut:
    pit = gis.get_pit(db)
    return SchemaFrameOut(**gis.get_schema_frame(db, pit))


@router.put("/topology/frame", response_model=SchemaFrameOut, summary="Изменить штамп (админ)")
def save_schema_frame(
    payload: SchemaFrameIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchemaFrameOut:
    pit = gis.get_pit(db)
    data = gis.save_schema_frame(db, pit, payload.model_dump())
    audit.add(
        "schema.frame_saved",
        entity="pit",
        entity_id=pit.id,
        detail=f"Обновлён штамп схемы: {data.get('object_name', '')[:60]}",
    )
    return SchemaFrameOut(**data)


@router.get("/topology/schema.pdf", summary="Печать схемы в PDF (A3, рамка и штамп)")
def schema_pdf(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    pit = gis.get_pit(db)
    data = schema_pdf_service.schema_pdf(db, pit)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="karier-schema.pdf"'},
    )


@router.get("/topology/issues", response_model=list[TopologyIssueOut], summary="Проверки схемы")
def topology_issues(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[TopologyIssueOut]:
    pit = gis.get_pit(db)
    return [TopologyIssueOut(**issue) for issue in topology.topology_issues(db, pit.id)]


@router.get("/topology/switching", summary="Журнал переключений")
def switching_log(
    limit: int = Query(default=100, ge=1, le=500),
    _: Employee = Depends(require_permission("asset.status.edit")),
    db: Session = Depends(get_db),
) -> dict:
    pit = gis.get_pit(db)
    rows = state_service.list_switching_ops(db, pit.id, limit=limit)
    return {
        "items": [
            {
                "id": str(row.id),
                "asset_id": str(row.asset_id),
                "asset_code": row.asset.code if row.asset else None,
                "asset_name": row.asset.name if row.asset else None,
                "action": row.action,
                "from_state": row.from_state,
                "to_state": row.to_state,
                "reason": row.reason,
                "performed_at": row.performed_at,
            }
            for row in rows
        ],
        "total": len(rows),
    }


# --- документы объекта -----------------------------------------------------

@router.get("/assets/{asset_id}/documents", summary="Документы объекта")
def list_asset_documents(
    asset_id: uuidlib.UUID,
    user: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    gis.get_asset(db, asset_id)
    rows = documents_service.list_documents(db, asset_id)
    return {
        "items": [
            documents_service.document_out(db, doc, employee_id=str(user.id)) for doc in rows
        ],
        "total": len(rows),
    }


# --- карта -----------------------------------------------------------------

@router.get("/map/layers/active", response_model=MapLayerOut, summary="Активная подложка")
def active_layer(
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> MapLayerOut:
    pit = gis.get_pit(db)
    layer = gis.get_active_layer(db, pit.id)
    if layer is None:
        raise not_found("Подложка карты не настроена")
    return gis.layer_out(layer)

@router.post("/asset-groups", response_model=AssetGroupOut, status_code=201, summary="Собрать объекты в группу")
def group_assets(
    payload: AssetGroupIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AssetGroupOut:
    parent = groups_service.create_group(db, admin, payload)
    return AssetGroupOut(parent_id=parent.id, children=len(payload.child_ids))


@router.post("/asset-groups/{asset_id}/ungroup", response_model=AssetGroupOut, summary="Разъединить группу")
def ungroup_assets(
    asset_id: uuidlib.UUID,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AssetGroupOut:
    parent = gis.get_asset(db, asset_id)
    count = groups_service.ungroup(db, parent, admin)
    return AssetGroupOut(parent_id=asset_id, children=count)

@router.get("/assets/{asset_id}/maintenance", response_model=list[MaintenanceOut], summary="Журнал ТО объекта")
def maintenance_list(
    asset_id: uuidlib.UUID,
    _: Employee = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[MaintenanceOut]:
    asset = gis.get_asset(db, asset_id)
    return [MaintenanceOut(**row) for row in maintenance_service.list_entries(db, asset)]


@router.post(
    "/assets/{asset_id}/maintenance",
    response_model=MaintenanceOut,
    status_code=201,
    summary="Добавить запись журнала ТО",
)
def maintenance_add(
    asset_id: uuidlib.UUID,
    payload: MaintenanceIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MaintenanceOut:
    asset = gis.get_asset(db, asset_id)
    return MaintenanceOut(**maintenance_service.add_entry(db, asset, admin, payload))


@router.delete("/maintenance/{entry_id}", summary="Удалить запись журнала ТО")
def maintenance_delete(
    entry_id: uuidlib.UUID,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    maintenance_service.delete_entry(db, entry_id, admin)
    return {"message": "Запись удалена", "id": str(entry_id)}

@router.post("/assets/{asset_id}/ports/ensure", summary="Создать вход/выход, если их нет")
def ensure_ports(
    asset_id: uuidlib.UUID,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    asset = gis.get_asset(db, asset_id)
    created = 0
    for code, name, kind in (("IN-1", "Ввод", "in"), ("OUT-1", "Выход", "out")):
        if not any(port.code == code for port in asset.ports):
            db.add(
                AssetPort(
                    id=uuidlib.uuid4(),
                    asset_id=asset.id,
                    code=code,
                    name=name,
                    kind=kind,
                    sort_order=0,
                )
            )
            created += 1
    db.commit()
    db.refresh(asset)
    return {"created": created, "ports": [{"id": str(p.id), "code": p.code} for p in asset.ports]}

@router.post("/schema/poles/generate", response_model=PolesResultOut, summary="Расставить опоры ВЛ")
def poles_generate(
    payload: PolesGenerateIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PolesResultOut:
    return PolesResultOut(
        **poles_service.generate(
            db,
            admin,
            type_code=payload.type_code,
            x1=payload.x1,
            y1=payload.y1,
            x2=payload.x2,
            y2=payload.y2,
            count=payload.count,
            start=payload.start,
            step=payload.step,
            prefix=payload.prefix,
            source_asset_id=payload.source_asset_id,
            target_asset_id=payload.target_asset_id,
            link_type=payload.link_type,
            path=[(float(p[0]), float(p[1])) for p in payload.path] if payload.path else None,
        )
    )


@router.post("/schema/poles/renumber", response_model=PolesResultOut, summary="Перенумеровать опоры")
def poles_renumber(
    payload: PolesRenumberIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PolesResultOut:
    return PolesResultOut(
        **poles_service.renumber(
            db,
            admin,
            type_code=payload.type_code,
            start=payload.start,
            step=payload.step,
            prefix=payload.prefix,
        )
    )

@router.post("/schema/poles/renumber-chain", response_model=PolesResultOut, summary="Перенумеровать опоры одной линии")
def poles_renumber_chain(
    payload: PolesRenumberChainIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PolesResultOut:
    return PolesResultOut(
        **poles_service.renumber_chain(
            db,
            admin,
            anchor_asset_id=payload.anchor_asset_id,
            link_id=payload.link_id,
            start=payload.start,
            step=payload.step,
            prefix=payload.prefix,
            type_code=payload.type_code,
        )
    )

@router.post("/composites/place", response_model=CompositeOut, summary="Разместить комплектное оборудование")
def place_composite(
    payload: CompositePlaceIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CompositeOut:
    return CompositeOut(
        **composite_service.place(
            db, admin, type_id=payload.type_id, x=payload.x, y=payload.y, name=payload.name
        )
    )


@router.post("/composites/{parent_id}/attach", response_model=CompositeOut, summary="Добавить ячейки в комплект")
def attach_composite(
    parent_id: uuidlib.UUID,
    payload: CompositeAttachIn,
    admin: Employee = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CompositeOut:
    parent = gis.get_asset(db, parent_id)
    return CompositeOut(**composite_service.attach(db, admin, parent, payload.child_ids))
