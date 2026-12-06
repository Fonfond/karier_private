"""Этап 4 «Универсализация ядра»: контейнерные шаблоны, площадки и связи.

Контракт, который здесь закрепляется (t3):

* универсальный конструктор ``gis.container_templates`` работает не только для
  электрики: шаблон «сантехническая гребенка» (родитель + 3 крана + 3 выхода)
  ставится на схему одной операцией и создаёт ровно 6 детей нужных типов;
* электрический регресс БКРУ-6 сохранён: по шаблону ``bkru`` через новый
  механизм создаются ровно 6 ячеек в порядке ``in, out, out, sectional, out, in``
  (секции 1,1,1,1,2,2), ПС 35/6 — 2 секции по 17 ячеек, как раньше;
* валидация шаблонов: неизвестный тип ребёнка, количество 0/51, цикл/ссылка на
  себя, а также 403 для оператора и наблюдателя;
* площадки: ``gis.pits`` — представление над ``gis.sites``, старый ORM/путь
  продолжает читать данные, ``site_type`` присутствует и правится админом;
* связи: ``links.link_kind`` по умолчанию ``cable``, API принимает
  ``pipe/air/signal``, backfill из ``link_type`` корректен, граф отдаёт вид связи;
* универсальные атрибуты: тип без voltage/электрических полей создаётся 201,
  а электрические типы по-прежнему проверяют несовпадение напряжения.

Тесты работают только на ``karier_test_db`` (см. ``tests/conftest.py``).
Созданные шаблоны контейнеров убирает локальная фикстура (в общей уборке
``conftest`` этой таблицы нет), остальные строки — стандартный
``isolate_created_rows``.
"""

from __future__ import annotations

import uuid
from collections import Counter

import pytest
from sqlalchemy import select, text

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.models import Asset, Employee, Pit, Role, Site

PROBLEM_JSON = "application/problem+json"
TEMPLATE_CODE_PREFIX = "qa4-"
SITE_TYPES = {"quarry", "plant", "shop", "substation", "other"}
LINK_KINDS = {"cable", "pipe", "air", "signal", "other"}


# --- вспомогательные функции ------------------------------------------------


def _db_session():
    return SessionLocal()


def _unique(prefix: str) -> str:
    """Суффикс, уникальный между прогонами (тестовая БД живёт между запусками)."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _cleanup_qa_templates() -> None:
    """Убрать контейнерные шаблоны, созданные этим файлом.

    ``gis.container_templates`` не входит в ``CLEANUP_TABLES`` conftest (там
    удаляются только объекты/связи/типы), поэтому иначе код шаблона упрётся в
    уникальный индекс при повторном прогоне.
    """
    db = _db_session()
    try:
        db.execute(
            text("delete from gis.container_templates where code like :prefix"),
            {"prefix": f"{TEMPLATE_CODE_PREFIX}%"},
        )
        db.commit()
    finally:
        db.close()


@pytest.fixture(autouse=True)
def cleanup_container_templates():
    _cleanup_qa_templates()
    yield
    _cleanup_qa_templates()


def _problem(response, expected_status: int) -> dict:
    """Разобрать problem+json: статус, код и читаемый detail обязательны."""
    assert response.status_code == expected_status, response.text
    assert response.headers["content-type"].startswith(PROBLEM_JSON), response.headers["content-type"]
    body = response.json()
    assert body["status"] == expected_status, body
    assert isinstance(body.get("code"), str) and body["code"], body
    assert isinstance(body.get("detail"), str) and body["detail"], body
    return body


def _create_type(client, headers, *, code: str, name: str, **extra) -> dict:
    payload = {"code": code, "name": name, "category": "equipment"}
    payload.update(extra)
    response = client.post("/api/asset-types", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _type_id(client, headers, code: str) -> str:
    rows = client.get("/api/asset-types", headers=headers)
    assert rows.status_code == 200, rows.text
    item = next((row for row in rows.json() if row["code"] == code), None)
    assert item is not None, f"тип {code} не найден в /api/asset-types"
    return item["id"]


def _create_asset(client, headers, type_code: str, name: str | None = None) -> dict:
    response = client.post(
        "/api/assets",
        headers=headers,
        json={"type_code": type_code, "name": name or f"QA4 {type_code} {uuid.uuid4().hex[:6]}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _ports(asset: dict) -> dict[str, dict]:
    return {port["code"]: port for port in asset.get("ports", [])}


def _template_code() -> str:
    return f"{TEMPLATE_CODE_PREFIX}{uuid.uuid4().hex[:10]}"


def _equipment_template_payload(
    *, code: str, parent_type_id: str, template_json: dict, name: str = "Шаблон QA"
) -> dict:
    return {
        "code": code,
        "name": name,
        "kind": "equipment",
        "parent_type_id": parent_type_id,
        "template_json": template_json,
    }


def _post_template(client, headers, payload: dict):
    return client.post("/api/container-templates", headers=headers, json=payload)


def _create_template(client, headers, payload: dict) -> dict:
    response = _post_template(client, headers, payload)
    assert response.status_code == 201, response.text
    return response.json()


def _cells_payload(*entries: dict) -> dict:
    """v2-шаблон состава: одна секция и перечисленные ячейки."""
    return {
        "version": 2,
        "sections": [
            {
                "section_no": 1,
                "label": "Секция 1",
                "cells": list(entries),
            }
        ],
    }


def _instantiate(client, headers, code: str, name: str) -> dict:
    response = client.post(
        f"/api/container-templates/{code}/instantiate",
        headers=headers,
        json={"x": 320.0, "y": 180.0, "name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _block_children(block_id: str) -> list[dict]:
    """Дочерние объекты блока из БД, упорядоченные по номеру ячейки."""
    db = _db_session()
    try:
        rows = db.scalars(
            select(Asset)
            .where(Asset.schema_block_id == uuid.UUID(block_id), Asset.deleted_at.is_(None))
            .order_by(Asset.cell_no, Asset.code)
        ).unique().all()
        return [
            {
                "id": str(row.id),
                "code": row.code,
                "name": row.name,
                "type_code": row.asset_type.code if row.asset_type else None,
                "cell_kind": row.cell_kind,
                "cell_no": row.cell_no,
                "section_no": row.section_no,
                "schema_role": row.schema_role,
            }
            for row in rows
        ]
    finally:
        db.close()


def _create_link(client, headers, *, from_port: str, to_port: str, **extra):
    payload = {"from_port_id": from_port, "to_port_id": to_port, "link_type": "cable"}
    payload.update(extra)
    return client.post("/api/links", headers=headers, json=payload)


def _role_headers(role_code: str) -> dict[str, str]:
    """Токен свежего сотрудника с ролью (как в test_schema_blocks)."""
    db = _db_session()
    try:
        role = db.scalar(select(Role).where(Role.code == role_code))
        assert role is not None, f"роль {role_code} не найдена"
        employee = Employee(
            id=uuid.uuid4(),
            tab_no=f"QA4-{uuid.uuid4().hex[:8].upper()}",
            full_name=f"QA4 {role_code}",
            role_id=role.id,
            status="active",
            otp_channel="manual",
        )
        db.add(employee)
        db.commit()
        token = create_access_token(
            str(employee.id), role=role_code, session_id=str(uuid.uuid4())
        )
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


# --- 1. Универсальный механизм: сантехническая гребенка ---------------------


def test_plumbing_manifold_template_creates_exactly_six_children(client, admin_headers):
    """1 родитель + 6 детей «Кран/Выход» через API → ровно 6 детей нужных типов."""
    tap = _unique("qa4_tap")
    outlet = _unique("qa4_outlet")
    parent = _unique("qa4_manifold")
    _create_type(client, admin_headers, code=tap, name="Кран (QA4)", equipment_class="switching")
    _create_type(client, admin_headers, code=outlet, name="Выход (QA4)", equipment_class="switching")
    _create_type(client, admin_headers, code=parent, name="Гребенка (QA4)", equipment_class="distribution")

    code = _template_code()
    template = _create_template(
        client,
        admin_headers,
        _equipment_template_payload(
            code=code,
            parent_type_id=_type_id(client, admin_headers, parent),
            template_json=_cells_payload(
                {"cell_kind": "out", "type_code": tap, "count": 3, "label": "Кран"},
                {"cell_kind": "out", "type_code": outlet, "count": 3, "label": "Выход"},
            ),
            name="Гребенка: краны и выходы",
        ),
    )
    assert template["children_count"] == 6, template
    assert template["kind"] == "equipment"
    assert template["parent_type_code"] == parent

    created = _instantiate(client, admin_headers, code, f"Гребенка QA4 {uuid.uuid4().hex[:6]}")
    assert created["children"] == 6, created
    assert len(created["child_ids"]) == 6
    assert created["kind"] == "equipment"

    children = _block_children(created["asset_id"])
    assert len(children) == 6, children
    assert Counter(child["type_code"] for child in children) == Counter({tap: 3, outlet: 3})
    assert sorted(child["cell_no"] for child in children) == [1, 2, 3, 4, 5, 6]

    # Дети видны и через старый путь внутренней структуры объекта.
    listed = client.get(f"/api/assets/{created['asset_id']}/children", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 6, listed.text


# --- 2. Регресс электрики: БКРУ-6 и ПС 17/секция ----------------------------


def test_bkru_container_template_creates_six_cells_in_contract_order(client, admin_headers):
    """Новый механизм по шаблону БКРУ создаёт ровно 6 ячеек в прежнем порядке."""
    template = client.get("/api/container-templates/bkru", headers=admin_headers)
    assert template.status_code == 200, template.text
    body = template.json()
    assert body["kind"] == "equipment"
    assert body["children_count"] == 6, body

    created = _instantiate(client, admin_headers, "bkru", f"БКРУ QA4 {uuid.uuid4().hex[:6]}")
    assert created["children"] == 6, created

    children = _block_children(created["asset_id"])
    assert [child["cell_kind"] for child in children] == [
        "in",
        "out",
        "out",
        "sectional",
        "out",
        "in",
    ], children
    assert [child["section_no"] for child in children] == [1, 1, 1, 1, 2, 2], children
    assert [child["cell_no"] for child in children] == [1, 2, 3, 4, 5, 6], children
    assert all(child["type_code"] == "cell" for child in children), children


def test_legacy_composite_bkru_is_unchanged(client, admin_headers):
    """Старый путь ``/api/schema/composite`` для электрики работает как раньше."""
    response = client.post(
        "/api/schema/composite",
        headers=admin_headers,
        json={
            "type_code": "bkru",
            "name": f"БКРУ legacy QA4 {uuid.uuid4().hex[:6]}",
            "code": f"QA4-BKRU-{uuid.uuid4().hex[:8].upper()}",
            "x": 320.0,
            "y": 180.0,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["children"] == 6, data
    assert [cell["cell_kind"] for cell in data["cells"]] == [
        "in",
        "out",
        "out",
        "sectional",
        "out",
        "in",
    ], data
    assert len(data["sections"]) == 2, data
    assert [len(section["cells"]) for section in data["sections"]] == [4, 2], data


def test_ps_substation_template_keeps_seventeen_cells_per_section(client, admin_headers):
    """ПС 35/6 через новый механизм: 2 секции по 17 ячеек, состав секции прежний."""
    template = client.get("/api/container-templates/substation", headers=admin_headers)
    assert template.status_code == 200, template.text
    body = template.json()
    assert body["children_count"] == 34, body
    assert body["template_json"][0]["cells_per_section"] == 17, body["template_json"]

    created = _instantiate(client, admin_headers, "substation", f"ПС QA4 {uuid.uuid4().hex[:6]}")
    assert created["children"] == 34, created

    children = _block_children(created["asset_id"])
    assert len(children) == 34, children
    by_section: dict[int | None, list[dict]] = {}
    for child in children:
        by_section.setdefault(child["section_no"], []).append(child)
    assert sorted(by_section) == [1, 2], by_section
    for section_no in (1, 2):
        section = by_section[section_no]
        assert len(section) == 17, (section_no, len(section))
        kinds = Counter(child["cell_kind"] for child in section)
        assert kinds == Counter({"in": 1, "out": 15, "sectional": 1}), (section_no, kinds)


# --- 3. Валидация шаблонов и права ------------------------------------------


def test_template_rejects_unknown_child_type(client, admin_headers):
    payload = _equipment_template_payload(
        code=_template_code(),
        parent_type_id=_type_id(client, admin_headers, "bkru"),
        template_json=_cells_payload(
            {"cell_kind": "out", "type_code": "qa4_no_such_type", "count": 2}
        ),
    )
    body = _problem(_post_template(client, admin_headers, payload), 422)
    assert body["code"] == "validation.failed", body
    assert "Тип ребёнка не найден" in body["detail"], body


def test_template_rejects_zero_and_too_many_children(client, admin_headers):
    parent_type_id = _type_id(client, admin_headers, "bkru")

    zero = _equipment_template_payload(
        code=_template_code(),
        parent_type_id=parent_type_id,
        template_json=_cells_payload({"cell_kind": "out", "type_code": "cell", "count": 0}),
    )
    body = _problem(_post_template(client, admin_headers, zero), 422)
    assert "Ноль детей" in body["detail"], body

    too_many = _equipment_template_payload(
        code=_template_code(),
        parent_type_id=parent_type_id,
        template_json=_cells_payload({"cell_kind": "out", "type_code": "cell", "count": 51}),
    )
    body = _problem(_post_template(client, admin_headers, too_many), 422)
    assert "Количество детей" in body["detail"], body


def test_template_rejects_self_and_mutual_cycle(client, admin_headers):
    parent_type_id = _type_id(client, admin_headers, "bkru")

    self_code = _template_code()
    self_payload = _equipment_template_payload(
        code=self_code,
        parent_type_id=parent_type_id,
        template_json=_cells_payload(
            {"cell_kind": "out", "type_code": "cell", "count": 1, "template_code": self_code}
        ),
    )
    body = _problem(_post_template(client, admin_headers, self_payload), 422)
    assert "сам на себя" in body["detail"], body

    first = _create_template(
        client,
        admin_headers,
        _equipment_template_payload(
            code=_template_code(),
            parent_type_id=parent_type_id,
            template_json=_cells_payload({"cell_kind": "out", "type_code": "cell", "count": 1}),
        ),
    )
    second = _create_template(
        client,
        admin_headers,
        _equipment_template_payload(
            code=_template_code(),
            parent_type_id=parent_type_id,
            template_json=_cells_payload(
                {
                    "cell_kind": "out",
                    "type_code": "cell",
                    "count": 1,
                    "template_code": first["code"],
                }
            ),
        ),
    )
    # Второй шаблон уже ссылается на первый; обратная ссылка замкнёт цикл.
    patched = client.patch(
        f"/api/container-templates/{first['id']}",
        headers=admin_headers,
        json={
            "template_json": _cells_payload(
                {
                    "cell_kind": "out",
                    "type_code": "cell",
                    "count": 1,
                    "template_code": second["code"],
                }
            )
        },
    )
    body = _problem(patched, 422)
    assert "цикл" in body["detail"].lower() or "сам на себя" in body["detail"].lower(), body


@pytest.mark.parametrize("role_code", ["operator", "viewer"])
def test_operator_and_viewer_cannot_create_templates(client, admin_headers, role_code):
    """Создание шаблонов — только админ: оператор/наблюдатель получают 403."""
    payload = _equipment_template_payload(
        code=_template_code(),
        parent_type_id=_type_id(client, admin_headers, "bkru"),
        template_json=_cells_payload({"cell_kind": "out", "type_code": "cell", "count": 1}),
    )
    headers = _role_headers(role_code)
    response = _post_template(client, headers, payload)
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "perm.denied", response.text

    # Чтение библиотеки шаблонов этим ролям доступно.
    listed = client.get("/api/container-templates", headers=headers)
    assert listed.status_code == 200, listed.text


# --- 4. Площадки: view gis.pits, ORM и site_type ----------------------------


def test_sites_view_and_old_orm_read_compatibility(client, admin_headers):
    """gis.pits остаётся представлением над gis.sites; старый ORM читает данные."""
    site_response = client.get("/api/site", headers=admin_headers)
    assert site_response.status_code == 200, site_response.text
    site = site_response.json()
    assert site["site_type"] in SITE_TYPES, site
    assert site["id"] and site["code"] and site["name"], site

    listed = client.get("/api/sites", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] >= 1, listed.text

    db = _db_session()
    try:
        relkinds = dict(
            db.execute(
                text(
                    "select c.relname, c.relkind from pg_class c "
                    "join pg_namespace n on n.oid = c.relnamespace "
                    "where n.nspname = 'gis' and c.relname in ('pits', 'sites')"
                )
            ).all()
        )
        assert relkinds == {"pits": "v", "sites": "r"}, relkinds
        view_definition = db.scalar(text("select pg_get_viewdef('gis.pits'::regclass, true)"))
        assert "sites" in view_definition.lower(), view_definition

        column = db.execute(
            text(
                "select is_nullable, column_default from information_schema.columns "
                "where table_schema = 'gis' and table_name = 'sites' and column_name = 'site_type'"
            )
        ).one()
        assert column.is_nullable == "NO", column
        assert "quarry" in (column.column_default or ""), column

        assert db.scalar(text("select count(*) from gis.pits")) == db.scalar(
            text("select count(*) from gis.sites")
        )
        assert db.scalar(
            text("select count(*) from gis.sites where site_type is null")
        ) == 0

        # Старый импорт Pit — это та же модель Site: старые select по Pit работают.
        assert Pit is Site
        pit_ids = [row.id for row in db.scalars(select(Pit)).all()]
        site_ids = [row.id for row in db.scalars(select(Site)).all()]
        assert pit_ids == site_ids and site["id"] in {str(item) for item in site_ids}

        # Старая карточка объекта по-прежнему отдаёт pit_id (и его алиас site_id).
        assets = client.get("/api/assets?limit=1", headers=admin_headers)
        assert assets.status_code == 200, assets.text
        items = assets.json()["items"]
        assert items, assets.text
        card = client.get(f"/api/assets/{items[0]['id']}", headers=admin_headers)
        assert card.status_code == 200, card.text
        card_body = card.json()
        assert card_body["pit_id"] == site["id"], card_body
        assert card_body["site_id"] == site["id"], card_body
    finally:
        db.close()

    for path in ("/api/topology/graph", "/api/map/layers/active"):
        response = client.get(path, headers=admin_headers)
        assert response.status_code == 200, (path, response.text)


def test_site_type_can_be_changed_by_admin(client, admin_headers):
    """site_type присутствует в API и правится админом; чужое значение — 422."""
    original = client.get("/api/site", headers=admin_headers).json()
    try:
        changed = client.patch(
            "/api/site", headers=admin_headers, json={"site_type": "plant"}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["site_type"] == "plant", changed.text
        assert client.get("/api/site", headers=admin_headers).json()["site_type"] == "plant"

        db = _db_session()
        try:
            assert db.scalar(
                text("select site_type from gis.sites where id = :id"),
                {"id": original["id"]},
            ) == "plant"
        finally:
            db.close()

        invalid = client.patch(
            "/api/site", headers=admin_headers, json={"site_type": "bogus"}
        )
        assert invalid.status_code == 422, invalid.text
    finally:
        restored = client.patch(
            "/api/site",
            headers=admin_headers,
            json={"site_type": original["site_type"]},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["site_type"] == original["site_type"]


# --- 5. Универсальные связи: link_kind --------------------------------------


def test_links_link_kind_default_and_universal_kinds(client, admin_headers):
    """По умолчанию cable; API принимает pipe/air/signal и отдаёт их назад."""
    asset_type = _unique("qa4_univ")
    _create_type(
        client,
        admin_headers,
        code=asset_type,
        name="Универсальный узел (QA4)",
        equipment_class="equipment",
        port_template={
            "ports": [
                {"code": "IN-1", "name": "Ввод", "kind": "in"},
                {"code": "OUT-1", "name": "Выход", "kind": "out"},
            ]
        },
    )

    pairs = []
    for _ in range(4):
        source = _create_asset(client, admin_headers, asset_type)
        target = _create_asset(client, admin_headers, asset_type)
        pairs.append((_ports(source)["OUT-1"]["id"], _ports(target)["IN-1"]["id"]))

    default = _create_link(client, admin_headers, from_port=pairs[0][0], to_port=pairs[0][1])
    assert default.status_code == 201, default.text
    assert default.json()["link_kind"] == "cable", default.text
    assert default.json()["link_type"] == "cable", default.text

    created_kinds = {}
    for kind, (from_port, to_port) in zip(("pipe", "air", "signal"), pairs[1:], strict=True):
        response = _create_link(
            client,
            admin_headers,
            from_port=from_port,
            to_port=to_port,
            link_kind=kind,
        )
        assert response.status_code == 201, (kind, response.text)
        body = response.json()
        assert body["link_kind"] == kind, body
        assert body["link_type"] == "cable", body
        created_kinds[kind] = body["id"]

    for kind, link_id in created_kinds.items():
        filtered = client.get(f"/api/links?link_kind={kind}", headers=admin_headers)
        assert filtered.status_code == 200, filtered.text
        assert link_id in {item["id"] for item in filtered.json()["items"]}, (kind, filtered.text)

    # PATCH перекрашивает вид связи, граф отдаёт link_kind для окраски схемы.
    patched = client.patch(
        f"/api/links/{created_kinds['signal']}",
        headers=admin_headers,
        json={"link_kind": "other"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["link_kind"] == "other", patched.text

    graph = client.get("/api/topology/graph", headers=admin_headers)
    assert graph.status_code == 200, graph.text
    edges = {edge["id"]: edge for edge in graph.json()["edges"]}
    assert edges[created_kinds["pipe"]]["link_kind"] == "pipe", edges.get(created_kinds["pipe"])
    assert edges[created_kinds["air"]]["link_kind"] == "air", edges.get(created_kinds["air"])
    assert edges[created_kinds["signal"]]["link_kind"] == "other", edges.get(created_kinds["signal"])


def test_links_link_kind_backfill_matches_link_type(client, admin_headers):
    """Backfill из link_type: кабельные виды → cable, внутренние/прочие → other."""
    db = _db_session()
    try:
        column = db.execute(
            text(
                "select is_nullable, column_default from information_schema.columns "
                "where table_schema = 'gis' and table_name = 'links' and column_name = 'link_kind'"
            )
        ).one()
        assert column.is_nullable == "NO", column
        assert "cable" in (column.column_default or ""), column

        assert db.scalar(
            text("select count(*) from pg_constraint where conname = 'ck_links_link_kind'")
        ) == 1

        rows = db.execute(
            text("select link_type, link_kind, count(*) from gis.links group by 1, 2")
        ).all()
        assert rows, "в тестовой БД нет связей для проверки backfill"
        cable_types = {"cable", "jumper", "busbar", "overhead"}
        for link_type, link_kind, count in rows:
            assert link_kind in LINK_KINDS, (link_type, link_kind)
            expected = "cable" if link_type in cable_types else "other"
            assert link_kind == expected, (link_type, link_kind, count)

        assert db.scalar(text("select count(*) from gis.links where link_kind is null")) == 0
        # Все старые виды связи по-прежнему принимаются ограничением link_type.
        assert db.scalar(
            text(
                "select count(*) from gis.links where link_type not in "
                "('cable', 'overhead', 'busbar', 'jumper', 'internal')"
            )
        ) == 0
    finally:
        db.close()


# --- 6. Универсальные атрибуты и электрический регресс ----------------------


def test_asset_type_without_voltage_created_201(client, admin_headers):
    """Тип без voltage/электрических полей создаётся 201, объект — тоже 201."""
    code = _unique("qa4_universal")
    created_type = _create_type(
        client,
        admin_headers,
        code=code,
        name="Универсальный объект (QA4)",
        equipment_class="equipment",
        fields=[],
        attr_schema={},
        required_attrs=[],
        port_template={"ports": [{"code": "IN-1", "name": "Ввод", "kind": "in"}]},
    )
    assert created_type["fields"] == [], created_type
    assert created_type["required_attrs"] == [], created_type
    assert created_type["attr_schema"] == {}, created_type
    assert not [field for field in created_type["fields"] if "voltage" in field["code"]]

    asset = _create_asset(client, admin_headers, code)
    assert asset["type"]["code"] == code, asset
    assert asset["attrs"] == {}, asset

    refreshed = client.get("/api/asset-types?with_fields=1", headers=admin_headers)
    assert refreshed.status_code == 200, refreshed.text
    stored = next(row for row in refreshed.json() if row["code"] == code)
    assert stored["fields"] == [], stored
    assert stored["required_attrs"] == [], stored


def test_electrical_types_still_reject_voltage_mismatch(client, admin_headers):
    """Электрические типы работают как раньше: 6 кВ ↔ 0,4 кВ — 422, но не для трубы."""
    six = _unique("qa4_elec6")
    low = _unique("qa4_elec04")
    for code, name, voltage in (
        (six, "Электрический узел 6 кВ (QA4)", 6.0),
        (low, "Электрический узел 0,4 кВ (QA4)", 0.4),
    ):
        _create_type(
            client,
            admin_headers,
            code=code,
            name=name,
            equipment_class="switching",
            port_template={
                "ports": [
                    {"code": "IN-1", "name": "Ввод", "kind": "in", "voltage_kv": voltage},
                    {"code": "OUT-1", "name": "Выход", "kind": "out", "voltage_kv": voltage},
                ]
            },
        )

    high_a = _create_asset(client, admin_headers, six)
    high_b = _create_asset(client, admin_headers, six)
    low_c = _create_asset(client, admin_headers, low)

    same = _create_link(
        client,
        admin_headers,
        from_port=_ports(high_a)["OUT-1"]["id"],
        to_port=_ports(high_b)["IN-1"]["id"],
    )
    assert same.status_code == 201, same.text
    assert same.json()["link_kind"] == "cable", same.text

    mismatch = _create_link(
        client,
        admin_headers,
        from_port=_ports(high_a)["OUT-1"]["id"],
        to_port=_ports(low_c)["IN-1"]["id"],
    )
    body = _problem(mismatch, 422)
    assert body["code"] == "link.voltage_mismatch", body

    # Та же пара портов универсальной трубой не блокируется напряжением.
    pipe = _create_link(
        client,
        admin_headers,
        from_port=_ports(high_a)["OUT-1"]["id"],
        to_port=_ports(low_c)["IN-1"]["id"],
        link_kind="pipe",
    )
    assert pipe.status_code == 201, pipe.text
    assert pipe.json()["link_kind"] == "pipe", pipe.text
