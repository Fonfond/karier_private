"""Этап 4 «Универсализация ядра»: площадки, link_kind, контейнерные шаблоны.

Revision ID: 0018_universal_core
Revises: 0017_schema_block_size
Create Date: 2026-12-06

Миграция additive/совместимая, рабочая логика БКРУ-6 не меняется:

1. ``gis.pits`` физически переименована в ``gis.sites``
   (``ALTER TABLE ... RENAME`` автоматически обновляет FK-ссылки всех таблиц).
   Для старых SQL/ORM-запросов создаётся автоматически обновляемое
   представление ``gis.pits`` (``SELECT * FROM gis.sites``). Добавлена колонка
   ``sites.site_type`` (quarry/plant/shop/substation/other, default quarry) с
   CHECK; существующие строки досыпаются значением ``quarry``.
2. ``gis.links.link_kind`` — универсальный вид связи
   (cable/pipe/air/signal/other, default cable). Backfill из старого
   ``link_type``: cable/jumper/busbar/overhead → cable, остальное → other.
   ``link_type`` остаётся рабочим для старых клиентов/отчётов.
3. ``gis.container_templates`` — единый источник контейнерных шаблонов.
   В неё переносятся **все** существующие строки ``gis.schema_blocks``
   (13 в эталонном сиде: 7 composite + 6 simple; в демо-базе больше), плюс
   встроенные составы БКРУ (ровно 6 ячеек), ПС 35/6 (17 ячеек на секцию) и
   КТП (0 ячеек + вводной разъединитель) для существующих типов оборудования.
   ``gis.schema_blocks`` не удаляется: старые запросы и сид продолжают работать,
   ``GET /api/schema/blocks`` читает новую таблицу и отдаёт прежнюю форму.

Данные не теряются: переименование сохраняет строки, FK и индексы; backfill
только заполняет новые колонки; перенос шаблонов копирующий. Откат:
удаляет container_templates, ``link_kind`` и ``site_type``, удаляет
представление ``gis.pits`` и возвращает таблице имя ``pits``.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

revision: str = "0018_universal_core"
down_revision: str | None = "0017_schema_block_size"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SITE_TYPES = ("quarry", "plant", "shop", "substation", "other")
LINK_KINDS = ("cable", "pipe", "air", "signal", "other")
CONTAINER_TEMPLATE_KINDS = ("schema_block", "equipment")

#: Старые кабельные виды связи → universal cable; остальное → other.
LINK_KIND_BACKFILL_SQL = """
UPDATE gis.links
   SET link_kind = CASE
                     WHEN link_type IN ('cable', 'jumper', 'busbar', 'overhead') THEN 'cable'
                     ELSE 'other'
                   END
 WHERE link_kind IS NULL OR link_kind = 'cable'
"""

#: Перенос библиотеки блоков: старые колонки → новые (kind = schema_block).
COPY_SCHEMA_BLOCKS_SQL = """
INSERT INTO gis.container_templates
       (id, code, name, icon, parent_type_id, template_json, is_active, sort,
        kind, block_type)
SELECT id, code, name, icon, asset_type_id, template_json, is_active, sort_order,
       'schema_block', block_type
  FROM gis.schema_blocks
ON CONFLICT (code) DO NOTHING
"""

# --- канонические составы (копия app/services/equipment_templates.py) --------
TEMPLATE_VERSION = 2
CELL_KIND_TITLES = {"in": "Вводная", "out": "Отходящая", "sectional": "Секционная"}
BKRU_SECTIONS = (
    (1, "Секция 1", 6.0, (("in", 1), ("out", 2), ("sectional", 1))),
    (2, "Секция 2", 6.0, (("out", 1), ("in", 1))),
)
PS_SECTIONS = ((1, "Секция 1 (35 кВ)", 35.0), (2, "Секция 2 (6 кВ)", 6.0))
PS_DEFAULT_CELLS = 17
KTP_DISCONNECTOR = {
    "cell_kind": "in",
    "type_code": "razedinitel",
    "label": "Вводной разъединитель",
    "voltage_kv": 6.0,
}
BKRU_CODES = {"bkru", "bkru_1", "bkru_2", "bkru_bkru", "bkru_standard"}
KTP_CODES = {"ktp", "ktp_1", "ktp_2"}
PS_CODES = {"ps_35", "ps_35_6_kv", "ps_35_6_kv_2", "ps_35_6", "substation", "tps"}


def _cell_entry(
    cell_kind: str, count: int = 1, label: str | None = None, *, voltage_kv: float | None = None
) -> dict[str, Any]:
    kind = str(cell_kind or "out").strip().lower()
    if kind not in CELL_KIND_TITLES:
        kind = "out"
    entry: dict[str, Any] = {
        "cell_kind": kind,
        "count": max(1, int(count or 1)),
        "label": label or CELL_KIND_TITLES[kind],
    }
    if voltage_kv is not None:
        entry["voltage_kv"] = voltage_kv
    return entry


def _ps_section_cells(cells_per_section: int) -> list[tuple[str, int]]:
    if cells_per_section <= 1:
        return [("in", 1)]
    return [("in", 1), ("out", cells_per_section - 2), ("sectional", 1)]


def builtin_template(profile: str) -> list[dict[str, Any]]:
    """Канонический v2-шаблон состава (как app.services.equipment_templates)."""
    if profile == "bkru":
        template: list[dict[str, Any]] = [
            {
                "version": TEMPLATE_VERSION,
                "profile": "bkru",
                "title": "БКРУ (6 ячеек)",
                "configurable": False,
                "cells": 6,
            }
        ]
        for section_no, label, voltage, cells in BKRU_SECTIONS:
            template.append(
                {
                    "version": TEMPLATE_VERSION,
                    "section_no": section_no,
                    "label": label,
                    "voltage_kv": voltage,
                    "cells": [
                        _cell_entry(kind, count, voltage_kv=voltage) for kind, count in cells
                    ],
                }
            )
        return template
    if profile == "ps_35_6":
        template = [
            {
                "version": TEMPLATE_VERSION,
                "profile": "ps_35_6",
                "title": "ПС 35/6 кВ (17 ячеек на секцию)",
                "configurable": True,
                "cells_per_section": PS_DEFAULT_CELLS,
                "section_count": len(PS_SECTIONS),
            }
        ]
        for section_no, label, voltage in PS_SECTIONS:
            template.append(
                {
                    "version": TEMPLATE_VERSION,
                    "section_no": section_no,
                    "label": label,
                    "voltage_kv": voltage,
                    "cells": [
                        _cell_entry(kind, count, voltage_kv=voltage)
                        for kind, count in _ps_section_cells(PS_DEFAULT_CELLS)
                    ],
                }
            )
        return template
    if profile == "ktp":
        return [
            {
                "version": TEMPLATE_VERSION,
                "profile": "ktp",
                "title": "КТП (без ячеек, вводной разъединитель)",
                "configurable": False,
                "cells": 0,
                "disconnector": dict(KTP_DISCONNECTOR),
            }
        ]
    return []


def profile_for_type(code: str | None, name: str | None) -> str | None:
    code_norm = (code or "").strip().lower()
    name_norm = (name or "").strip().lower()
    if code_norm in BKRU_CODES or "бкру" in name_norm:
        return "bkru"
    if code_norm in KTP_CODES or "ктп" in name_norm:
        return "ktp"
    if code_norm in PS_CODES or "пс-" in name_norm or "пс " in name_norm or "подстанц" in name_norm:
        return "ps_35_6"
    return None


asset_types_tbl = sa.table(
    "asset_types",
    sa.column("id", sa.Uuid()),
    sa.column("code", sa.String()),
    sa.column("name", sa.String()),
    sa.column("icon", sa.String()),
    sa.column("is_active", sa.Boolean()),
    schema="gis",
)

container_templates_tbl = sa.table(
    "container_templates",
    sa.column("id", sa.Uuid()),
    sa.column("code", sa.String()),
    sa.column("name", sa.String()),
    sa.column("icon", sa.String()),
    sa.column("parent_type_id", sa.Uuid()),
    sa.column("template_json", postgresql.JSONB()),
    sa.column("is_active", sa.Boolean()),
    sa.column("sort", sa.Integer()),
    sa.column("kind", sa.String()),
    sa.column("block_type", sa.String()),
    schema="gis",
)


def _insert_equipment_templates(bind: sa.Connection) -> int:
    """Встроенные составы БКРУ/ПС/КТП для существующих типов оборудования."""
    rows = bind.execute(
        select(
            asset_types_tbl.c.id,
            asset_types_tbl.c.code,
            asset_types_tbl.c.name,
            asset_types_tbl.c.icon,
        )
    ).all()
    created = 0
    for row in rows:
        profile = profile_for_type(row.code, row.name)
        if profile is None:
            continue
        exists = bind.execute(
            select(container_templates_tbl.c.id).where(
                container_templates_tbl.c.code == row.code
            )
        ).scalar_one_or_none()
        if exists is not None:
            continue
        bind.execute(
            container_templates_tbl.insert().values(
                id=uuid.uuid4(),
                code=row.code[:64],
                name=str(row.name)[:128],
                icon=row.icon or "▣",
                parent_type_id=row.id,
                template_json=builtin_template(profile),
                is_active=True,
                sort=50,
                kind="equipment",
                block_type="composite",
            )
        )
        created += 1
    return created


def upgrade() -> None:
    # --- 1. Площадки: pits → sites + представление совместимости ------------
    op.rename_table("pits", "sites", schema="gis")
    op.execute("CREATE VIEW gis.pits AS SELECT * FROM gis.sites")
    op.execute(
        "COMMENT ON VIEW gis.pits IS "
        "'Совместимость этапа 4: представление gis.pits над таблицей gis.sites'"
    )
    op.add_column(
        "sites",
        sa.Column("site_type", sa.String(length=24), nullable=False, server_default="quarry"),
        schema="gis",
    )
    op.create_check_constraint(
        "ck_sites_type",
        "sites",
        "site_type in ('quarry','plant','shop','substation','other')",
        schema="gis",
    )
    op.execute("UPDATE gis.sites SET site_type = 'quarry' WHERE site_type IS NULL")

    # --- 2. Универсальный вид связи ----------------------------------------
    op.add_column(
        "links",
        sa.Column("link_kind", sa.String(length=16), nullable=False, server_default="cable"),
        schema="gis",
    )
    op.execute(LINK_KIND_BACKFILL_SQL)
    op.create_check_constraint(
        "ck_links_link_kind",
        "links",
        "link_kind in ('cable','pipe','air','signal','other')",
        schema="gis",
    )
    op.create_index("ix_links_kind", "links", ["link_kind"], schema="gis")

    # --- 3. Контейнерные шаблоны -------------------------------------------
    op.create_table(
        "container_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("icon", sa.String(length=16), nullable=True),
        sa.Column("parent_type_id", sa.Uuid(), nullable=True),
        sa.Column(
            "template_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "kind", sa.String(length=24), nullable=False, server_default="equipment"
        ),
        sa.Column("block_type", sa.String(length=16), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["parent_type_id"], ["gis.asset_types.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_container_templates_code"),
        sa.CheckConstraint(
            "kind in ('schema_block','equipment')",
            name="ck_container_templates_kind",
        ),
        sa.CheckConstraint(
            "block_type is null or block_type in ('composite','simple')",
            name="ck_container_templates_block_type",
        ),
        schema="gis",
        comment=(
            "Универсальный контейнерный шаблон: блок схемы или состав "
            "комплектного оборудования (этап 4)"
        ),
    )
    op.create_index(
        "ix_container_templates_kind",
        "container_templates",
        ["kind", "sort"],
        schema="gis",
    )

    bind = op.get_bind()
    # 3.1. Библиотека блоков: все существующие schema_blocks (13 в эталонном сиде)
    bind.execute(sa.text(COPY_SCHEMA_BLOCKS_SQL))
    # 3.2. Составы оборудования: БКРУ-6 / ПС-17 / КТП-0+разъединитель
    _insert_equipment_templates(bind)


def downgrade() -> None:
    op.drop_index("ix_container_templates_kind", table_name="container_templates", schema="gis")
    op.drop_table("container_templates", schema="gis")

    op.drop_index("ix_links_kind", table_name="links", schema="gis")
    op.drop_constraint("ck_links_link_kind", "links", schema="gis")
    op.drop_column("links", "link_kind", schema="gis")

    op.drop_constraint("ck_sites_type", "sites", schema="gis")
    op.drop_column("sites", "site_type", schema="gis")

    # Представление зависит от sites: сначала удалить его, затем вернуть имя.
    op.execute("DROP VIEW IF EXISTS gis.pits")
    op.rename_table("sites", "pits", schema="gis")
