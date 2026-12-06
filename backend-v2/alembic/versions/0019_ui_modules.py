"""Этап 5 «Динамический UI»: конфигурация модулей интерфейса на площадке.

Revision ID: 0019_ui_modules
Revises: 0018_universal_core
Create Date: 2026-12-06

Миграция **только additive**: добавляет в ``gis.sites`` одну JSONB-колонку
``ui_modules`` со значением по умолчанию ``'{}'``.

Почему per-site JSONB, а не отдельная таблица ``system_ui_modules``:

* каталог модулей — это код (``app/services/ui_config.py``), а не данные:
  подписи, группы и значения по умолчанию должны ехать вместе с релизом;
* состояние — это 9 булевых флагов на площадку. Отдельная таблица дала бы
  JOIN/миграцию строк при каждом изменении каталога, JSONB — одна колонка и
  атомарная запись снимка;
* этап 4 уже ввёл мультиплощадочность (``gis.sites``), поэтому конфигурация
  логично живёт на площадке и в будущем не потребует переноса данных;
* ``{}`` = «все модули включены»: старые строки, старый UI и отсутствие
  конфигурации работают без изменений (обратная совместимость).

Данные не теряются: колонка добавляется с NOT NULL DEFAULT ``'{}'``, поэтому
все существующие площадки сразу получают пустой объект (= всё включено).
Откат удаляет только эту новую колонку; остальные данные ``gis.sites``,
объекты, схема, аудит не затрагиваются.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_ui_modules"
down_revision: str | None = "0018_universal_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UI_MODULES_COMMENT = "Модули интерфейса (этап 5): {} = все включены"


def upgrade() -> None:
    op.add_column(
        "sites",
        sa.Column(
            "ui_modules",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment=UI_MODULES_COMMENT,
        ),
        schema="gis",
    )
    # Существующие площадки явно получают пустой объект (server_default
    # заполнил бы их и сам, UPDATE делает состояние очевидным и проверяемым).
    op.execute("UPDATE gis.sites SET ui_modules = '{}'::jsonb WHERE ui_modules IS NULL")


def downgrade() -> None:
    op.drop_column("sites", "ui_modules", schema="gis")
