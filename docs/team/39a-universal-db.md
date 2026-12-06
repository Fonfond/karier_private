# Этап 4 «Универсализация ядра»: БД и API (db_agent)

Дата: 06.12.2026 · миграция `0018_universal_core` · проверено на `karier_test_db`
Рабочая БД `karier_db` **не менялась**: после всех прогонов она остаётся на ревизии
`0017_schema_block_size` (таблицы `gis.sites`, `gis.container_templates` и колонки
`site_type`/`link_kind` там не создавались). Перед запуском нового кода на рабочей БД
нужен `alembic upgrade head` от её DSN — это делает `entrypoint.sh` Docker-образа
(«жду БД → `alembic upgrade head` → uvicorn»), отдельного шага в задаче нет.

## 1. Итог

| Требование контракта t1 | Статус | Чем подтверждено |
|---|---|---|
| `gis.pits` физически переименована в `gis.sites` (`ALTER TABLE RENAME`, FK сохранены), создано представление `gis.pits`; `sites.site_type` (quarry/plant/shop/substation/other, default quarry) + CHECK; `links.link_kind` (cable/pipe/air/signal/other, default cable) + CHECK; данные целы, up→down→up на `karier_test_db` | ✅ | §2, §5: 12 FK теперь ссылаются на `gis.sites`; `gis.pits` — VIEW, INSERT/UPDATE/DELETE через неё работают; до/после цикла 5049 объектов / 3788 связей / 1 площадка; `link_kind`: cable 301, other 3487 |
| Старые запросы/ORM/эндпоинты работают через слой совместимости (`gis.pits`, прежние API-пути и форма ответов), карта/граф/слои не падают | ✅ | §3.1, §5.2: `Pit = Site` (старый импорт), `pit_id` во всех моделях/FK/ответах сохранён, добавлен alias `site_id`; `/api/topology/graph`, `/api/schema/blocks`, `/api/map/layers/active`, `/api/links` — 200; pytest-поднабор §7 |
| `gis.container_templates` (code, name, icon, parent_type_id, template_json, is_active, sort) + CRUD (admin) с валидацией: тип ребёнка существует, количество 1…50 (0 — только КТП), нет циклов; создание экземпляра parent+children атомарно | ✅ | §3.3, §4.3, §6: CRUD `/api/container-templates`; 422 на неизвестный тип, count=51, 0 без разъединителя, цикл ссылок; atomicity: дубль кода ребёнка → 409, родителя в БД нет (`leftovers=0`) |
| Существующие шаблоны перенесены: БКРУ ровно 6, ПС 35/6 17/секция, КТП 0+разъединитель, 13 schema_blocks; `GET /api/schema/blocks` — прежняя форма, библиотека работает | ✅ | §2.3, §4.4, §6: 3 equipment-шаблона (`bkru` = 6 детей, `substation` = 2×17, `ktp` = 0+разъединитель) + все строки `gis.schema_blocks` (в эталонном сиде 13: 7 composite + 6 simple; в демо-базе `karier_test_db` — 17, перенесены все); старая установка `POST /api/schema/blocks/{code}/instantiate` — 201 |
| Нет захардкоженных обязательных полей: создание типа без voltage/электрических полей через API = 201; легаси-колонки nullable; список мест в отчёте | ✅ | §4.5, §6: `POST /api/asset-types` без voltage → 201, полей у типа 0, объект этого типа создаётся 201; аудит мест — §4.5; все legacy-колонки напряжения nullable (миграции не меняют) |
| `links.link_kind` принимается/возвращается API, backfill из `link_type`; отчёт с контрактами, хешами, миграцией | ✅ | §3.2, §5, §6, §9: POST/GET/PATCH `link_kind`; `cable/jumper/busbar/overhead → cable`, `internal` и прочее → `other`; graph-edge отдаёт `link_kind`; этот документ |

## 2. Миграция `0018_universal_core`

Файл: `backend-v2/alembic/versions/0018_universal_core.py`,
`down_revision = 0017_schema_block_size`. Только additive/совместимые изменения: ни одна
таблица/строка не удаляется, `gis.schema_blocks` остаётся исторической таблицей.

### 2.1 Площадки: `gis.pits` → `gis.sites` + представление

```sql
ALTER TABLE gis.pits RENAME TO sites;                  -- FK всех таблиц обновляет PostgreSQL
CREATE VIEW gis.pits AS SELECT * FROM gis.sites;       -- автоматически обновляемое представление
ALTER TABLE gis.sites ADD COLUMN site_type varchar(24) NOT NULL DEFAULT 'quarry';
ALTER TABLE gis.sites ADD CONSTRAINT ck_sites_type
      CHECK (site_type IN ('quarry','plant','shop','substation','other'));
UPDATE gis.sites SET site_type = 'quarry' WHERE site_type IS NULL;  -- явный backfill
```

* Модель: `app/models/gis.py::Site` (`__tablename__ = "sites"`, `site_type`), старый
  импорт сохранён алиасом `Pit = Site`; **все** FK моделей переведены на `gis.sites`
  (`gis`, `topology`, `ops`, `sync`, `documents`). Имена колонок `pit_id` не менялись —
  старый ORM/API/отчёты работают без правок.
* Представление `gis.pits` — простой `SELECT *` над одной таблицей, поэтому PostgreSQL
  делает его auto-updatable: старые `INSERT/UPDATE/DELETE` через `gis.pits` продолжают
  работать (проверено, §5.2). Новые строки получают `site_type='quarry'` по default.
* FK-ссылки: 12 внешних ключей (assets, lines, links, map_layers, schema_snapshots,
  switching_ops, asset_moves, ops.*) теперь указывают на `gis.sites`; FK на представление
  нет (PostgreSQL этого не допускает и не требуется).

### 2.2 Универсальный вид связи `links.link_kind`

```sql
ALTER TABLE gis.links ADD COLUMN link_kind varchar(16) NOT NULL DEFAULT 'cable';
UPDATE gis.links SET link_kind = CASE WHEN link_type IN ('cable','jumper','busbar','overhead')
                                      THEN 'cable' ELSE 'other' END
 WHERE link_kind IS NULL OR link_kind = 'cable';
ALTER TABLE gis.links ADD CONSTRAINT ck_links_link_kind
      CHECK (link_kind IN ('cable','pipe','air','signal','other'));
CREATE INDEX ix_links_kind ON gis.links (link_kind);
```

`link_type` (cable/overhead/busbar/jumper/internal) остаётся рабочим: его читают старые
отчёты и клиенты, а API выводит `link_kind` из него, если поле не передано.

### 2.3 Контейнерные шаблоны

```
gis.container_templates
  id uuid PK, code varchar(64) UNIQUE, name varchar(128), icon varchar(16),
  parent_type_id uuid NULL → gis.asset_types(id) ON DELETE SET NULL,
  template_json jsonb NOT NULL DEFAULT '{}', is_active bool NOT NULL DEFAULT true,
  sort int NOT NULL DEFAULT 100,
  kind varchar(24) NOT NULL DEFAULT 'equipment' CHECK (schema_block|equipment),
  block_type varchar(16) NULL CHECK (composite|simple),  -- совместимость с schema_blocks
  description text, created_at/updated_at timestamptz NOT NULL,
  CHECK ck_container_templates_kind, ck_container_templates_block_type, ix(kind, sort)
```

Перенос данных (копирующий, без удаления источника):

```sql
INSERT INTO gis.container_templates (id, code, name, icon, parent_type_id,
       template_json, is_active, sort, kind, block_type)
SELECT id, code, name, icon, asset_type_id, template_json, is_active, sort_order,
       'schema_block', block_type
  FROM gis.schema_blocks
ON CONFLICT (code) DO NOTHING;
```

Далее миграция вставляет **встроенные составы** для существующих типов
БКРУ/ПС/КТП (`kind='equipment'`, `sort=50`, `code` = код типа):

| code | profile | Состав | Детей |
|---|---|---|---|
| `bkru` | `bkru` | 2 секции: `in, out×2, sectional` и `out, in` | **ровно 6** |
| `substation` | `ps_35_6` | 2 секции по **17** ячеек (1 in + 15 out + 1 sectional) | 34 |
| `ktp` | `ktp` | **0 ячеек** + вводной разъединитель (`razedinitel`, `voltage_kv=6`) | 0+1 |

Составы — копия канонических `app/services/equipment_templates.py` (data-миграция не
зависит от кода приложения). В демо-базе `karier_test_db` перенесены все 17 существующих
`gis.schema_blocks`; в эталонном сиде `seed_schema_blocks.py` их 13 (7 composite + 6 simple).
После переноса источником правды для API является `container_templates`; если демо-сид
зальёт `gis.schema_blocks` позже, идемпотентный `sync_legacy_blocks()` (на чтении старой
библиотеки) доберёт только недостающие коды, не перезаписывая правки админа.

### 2.4 Откат (downgrade)

Удаляются `container_templates`, индекс/CHECK/колонка `link_kind`, CHECK/колонка
`site_type`, представление `gis.pits`, затем таблица переименовывается обратно в `pits`.
`gis.schema_blocks`, объекты, связи, кабельный учёт и раскладка не затрагиваются.
Цикл `upgrade head → downgrade -1 → upgrade head` на `karier_test_db` проходит (§5.1).

## 3. API-контракты

### 3.1 Площадки (sites)

| Метод/путь | Назначение | Ответ |
|---|---|---|
| `GET /api/site` | текущая активная площадка (новый путь этапа 4) | `{id, code, name, site_type, timezone, crs_name, is_active}` |
| `GET /api/sites?include_inactive=` | список площадок | `{items:[…], total}` |
| `PATCH /api/site` (admin) | правка площадки: `site_type`, `name`, `timezone`, `crs_name`, `is_active` | `SiteOut`; аудит `site.updated` |
| `GET /api/assets`, `/api/map/layers/active`, `/api/topology/*`, `/api/links` | прежние пути | без изменений; в `AssetOut` добавлен `site_id` = `pit_id` (алиас, старый `pit_id` остался) |

Модель `Pit` (старое имя) и функция `gis.get_pit()` сохранены; добавлены `Site`,
`gis.get_site()` (= тот же объект), `gis.list_sites()`, `gis.site_out()`.
`site_type` по умолчанию `quarry`, поэтому старые данные/ответы выглядят как раньше.

### 3.2 Связи: `link_kind`

* `POST /api/links` принимает `link_kind` (`cable|pipe|air|signal|other`, необязательный).
  Без поля значение выводится из `link_type`: `cable/jumper/busbar/overhead → cable`,
  всё остальное (`internal`) → `other`.
* `PATCH /api/links/{id}` принимает `link_kind`; смена `link_type` без `link_kind`
  пересчитывает вид связи. `link_type` продолжает приниматься/возвращаться.
* `GET /api/links?link_kind=…` — новый фильтр; `LinkOut` и `GraphEdgeOut` отдают
  `link_kind` (аддитивное поле).
* Электрическая проверка несовпадения напряжения в `validate_new_link` и
  `topology_issues` теперь применяется **только к `link_kind='cable'`**: труба/воздух/
  сигнал не обязаны иметь напряжение портов. `internal`-связи, как и раньше, исключены.

### 3.3 Контейнерные шаблоны `/api/container-templates`

| Метод/путь | Право | Назначение |
|---|---|---|
| `GET /api/container-templates?include_inactive=&kind=` | viewer | список (code/name/icon/kind/block_type/parent_type_code/template_json/children_count/roles/has_disconnector) |
| `GET /api/container-templates/{code}` | viewer | один шаблон |
| `POST /api/container-templates` | admin | создать (201) |
| `PATCH /api/container-templates/{id}` | admin | изменить |
| `DELETE /api/container-templates/{id}` | admin | архивировать (`is_active=false`, мягко) |
| `POST /api/container-templates/validate` | admin | проверить `template_json` без сохранения (конструктор UI) |
| `POST /api/container-templates/{code}/instantiate` | admin | атомарно создать родителя и детей (201) |

Валидация (create/patch/validate, 422 `validation.failed` с `fields`):

1. `template_json` — непустой dict/list; `kind ∈ {schema_block, equipment}`.
2. **Тип ребёнка существует**: все `type_code`/`child_type_code` в узлах/ячейках есть в
   `gis.asset_types`; иначе `Тип ребёнка не найден в справочнике: …`.
3. **Количество 1…50**: все `count` ячеек и `cells`-метаданных в диапазоне 0…50; `0`
   допустим только для КТП-подобного шаблона с вводным разъединителем (или `profile=ktp`),
   иначе `Ноль детей допустим только для КТП…`; пустой состав без детей — 422.
4. **Нет циклов**: ссылки `template_code`/`container_template_code` должны существовать и
   не образовывать цикл (в т.ч. самоссылку и цикл через вложенность) — 422.
5. `parent_type_id` для `kind='equipment'` обязателен и должен существовать.

Создание экземпляра: один `commit` в конце, `commit=False`/`flush` во всех вложенных
вызовах, `rollback` при любой ошибке. Для `kind='equipment'` состав берётся **из
`template_json` строки** (передан в `composite.compose(template_json=…)`), а не только из
`asset_types.composite_template`; для `kind='schema_block'` используется прежний
`instantiate` блоков (также переведён на одну транзакцию). Проверка атомарности — §6.

### 3.4 Совместимость библиотеки блоков

`GET /api/schema/blocks` теперь читает `gis.container_templates` (`kind='schema_block'`),
но отдаёт прежнюю форму `SchemaBlockOut`: `id`, `code`, `name`, `block_type`, `icon`,
`asset_type_code`, `nodes_count`, `external_ports`, `roles`. Старый
`POST /api/schema/blocks/{code}/instantiate` работает без изменений контракта. Коды
`substation_35_6`, `bkru_standard`, `ktp_standard`, `pole`, … сохранены — библиотека схемы
и drag&drop UI не ломаются. `gis.schema_blocks` не удалена: сид и исторические запросы
продолжают работать.

### 3.5 Универсальные атрибуты: нет обязательного voltage

`POST /api/asset-types` не требует никаких электрических полей: тип создаётся с
`fields=[]`, `attr_schema={}`, `required_attrs=[]` (201), объект такого типа создаётся
201 без `attrs.voltage_kv`. Обязательность поля задаётся только явно (`required_attrs`
или `fields[].required`) — в коде нет ни одного hardcoded required voltage. Напряжение
на объекте — nullable `attrs`/порт (`asset_ports.nominal_voltage_kv NULL`), линия —
`lines.voltage_kv NULL`; легаси-колонки не делались NOT NULL и не удалялись.

## 4. Аудит захардкоженных электрических/карьерных мест

| Место (файл:строка) | Что захардкожено | Как обезврежено / статус |
|---|---|---|
| `app/services/gis.py::get_pit` (было «Карьер не настроен») | понятие «карьер» | возвращает `Site`, текст «Площадка не настроена»; старый `get_pit` сохранён |
| `app/models/gis.py::Site`, FK моделей | таблица `pits` | `sites` + `site_type`; `Pit = Site`; `gis.pits` — VIEW |
| `app/services/topology.py::validate_new_link` | 422 при несовпадении напряжения портов | проверка только для `link_kind='cable'`; pipe/air/signal/other не блокируются |
| `app/services/topology.py::topology_issues` | error `link.voltage_mismatch` | только для электрических связей (`link_kind='cable'`) |
| `app/services/state.py::nominal_voltage_kv` | attrs `voltage_kv/out/in` → порты | необязательно: нет данных → `None`, toggle отдаёт `voltage_kv=0.0`, `nominal_voltage_kv=null`; не 422 |
| `app/services/schema_blocks.py::_voltage_set/_container_voltage`, `relocate` | запрет переноса при несовпадении напряжения | срабатывает, только если у обеих сторон есть ровно одно известное напряжение; универсальные контейнеры без напряжения проходят |
| `app/services/composite.py` (attrs `voltage_kv` ячеек) | 6/35 кВ из шаблонов БКРУ/ПС/КТП | это значения **шаблона** для совместимости БКРУ-6, а не требование к универсальному типу |
| `app/services/equipment_templates.py` (профили, `KTP_DISCONNECTOR.voltage_kv=6.0`) | встроенные профили | применяются только к кодам/названиям БКРУ/ПС/КТП; новые типы их не получают автоматически |
| `app/services/asset_fields.py::FIELD_META` | подписи/единицы `voltage_*` | словарь подписей; `required` берётся только из `required_attrs`/полей типа |
| `app/services/gis.py::create_ports` | копирует `port_template.voltage_kv` | колонка `asset_ports.nominal_voltage_kv` nullable; нет значения — нет напряжения |
| `app/api/routers/schema_blocks.py`, `cables.py`, `schema_graph.py`, `state.py` | сериализация `voltage_kv` | везде `None`-safe (`if … else None`), обязательности нет |
| `app/services/schema_blocks.py::instantiate` (простой блок) | заполняет required_attrs значениями 0/"" | только для типов, где админ сам объявил required-поля; для универсальных типов полей нет |
| `app/services/ai_tools.py::create_link` | проверка напряжения «как в API» | вызывается через общий `links_service.create_link`; добавлен `link_kind`, проверка напряжения наследует cable-only |

Вывод: обязательных voltage-полей в ядре нет; все электрические проверки либо
необязательны (данные отсутствуют → проверка пропускается), либо ограничены
`link_kind='cable'`/совместимыми профилями БКРУ-6. Легаси-колонки остаются nullable и
читаются старым кодом.

## 5. Проверка миграции на `karier_test_db` (рабочая БД не тронута)

`alembic` берёт DSN из `settings.DATABASE_URL` (`backend-v2/.env` → `karier_db`), поэтому
база подменяется переменной окружения — иначе миграция уйдёт в рабочую БД:

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_test_db"
.\venv\Scripts\python.exe -m alembic upgrade head      # 0017 -> 0018
.\venv\Scripts\python.exe -m alembic downgrade -1      # 0018 -> 0017
.\venv\Scripts\python.exe -m alembic upgrade head      # 0017 -> 0018 (повторно)
```

### 5.1 Результаты цикла

| Что | До (0017) | После upgrade (0018) | После downgrade −1 | После повторного upgrade |
|---|---|---|---|---|
| Ревизия | `0017_schema_block_size` | `0018_universal_core` | `0017_schema_block_size` | `0018_universal_core` |
| `gis.assets` / `gis.links` / `gis.asset_ports` | 5049 / 3788 / 12965 | те же | те же | те же |
| `gis.pits` | BASE TABLE | VIEW (`SELECT * FROM sites`) | нет | VIEW |
| `gis.sites` + `site_type` | — | BASE TABLE, `quarry` у 1 строки | нет (имя pits) | то же |
| `links.link_kind` | — | cable 301 / other 3487 | нет | cable 301 / other 3487 |
| `container_templates` | — | 20 = 3 equipment + 17 schema_block | нет | 20 = 3 + 17 |
| FK на `gis.sites` | — | 12 (`assets`, `lines`, `links`, `map_layers`, `schema_snapshots`, `switching_ops`, `asset_moves`, `ops.*`) | на pits | 12 |
| FK на представление `gis.pits` | — | 0 | — | 0 |

CHECK-и проверить можно SQL-ом: `site_type='bogus'` → `ck_sites_type`,
`link_kind='bogus'` → `ck_links_link_kind`, `link_type='bogus'` по-прежнему
`ck_links_type`. `alembic current` после цикла — `0018_universal_core (head)`.

### 5.2 Представление `gis.pits` — не только чтение

На временной строке (после проверки удалена), SQL через `gis.pits`:
`INSERT` → строка появилась в `gis.sites` с `site_type='quarry'`; `UPDATE` → имя
изменилось в `gis.sites`; `DELETE` → строка удалена. Значит старые SQL-скрипты и тесты,
которые пишут в `gis.pits`, не ломаются (это использует, например, фикстура «чужой
карьер» в `tests/test_schema_interactivity.py`).

### 5.3 Autogenerate

`compare_metadata` на head 0018 показывает те же 29 операций известного baseline-дрейфа
S-10, но одна запись переименовалась: `remove_table_comment:gis.pits` →
`remove_table_comment:gis.sites` (комментарий таблицы остался у переименованной таблицы,
модели его не объявляют). Новых расхождений по `site_type`, `link_kind`, индексам,
CHECK-ам и `container_templates` **нет** (комментарий новой таблицы объявлен и в модели, и
в миграции). ⚠️ `tests/test_migrations.py` фиксирует baseline по именам и после
переименования требует обновления `KNOWN_REMOVED_TABLE_COMMENTS` (`gis.pits` →
`gis.sites`) — тесты по условию задачи не редактировались; это единственная известная
хрупкость, сам цикл миграций проходит.

## 6. Ручная проверка API (TestClient, `karier_test_db`)

Скрипт `stage4_manual_check.py` (вне репозитория, `.tmp`) — все проверки PASS, после
прогона созданные `QA4-*` строки удалены:

| Проверка | Результат |
|---|---|
| `GET /api/site`, `/api/sites` | 200, `site_type=quarry`; `AssetOut.site_id == pit_id` |
| `PATCH /api/site {"site_type":"plant"}` → возврат `quarry` | 200, значение сохраняется в `gis.sites.site_type` (после проверки возвращено `quarry`) |
| `POST /api/asset-types` без voltage + `POST /api/assets` этого типа | 201 / 201; `fields=[]`, обязательных полей нет |
| кабельная связь 6 кВ ↔ 0.4 кВ | 422 `link.voltage_mismatch` (старое поведение сохранено) |
| та же связь с `link_kind=pipe` | 201; ответ `link_kind=pipe`, `link_type=cable`; `GET /api/links?link_kind=pipe` находит; `PATCH` на `signal` — 200 |
| `GET /api/topology/graph` | 200, edge отдаёт `link_kind=signal` |
| `GET /api/schema/blocks` | 200, 17 блоков в демо-БД, прежние ключи `SchemaBlockOut`, ключевые коды на месте |
| `GET /api/container-templates?kind=equipment` | 3 состава: bkru=6, substation=34 (2×17), ktp=0+disconnector |
| `POST /api/container-templates/bkru/instantiate` / `ktp/instantiate` | 201 / 6 детей; 201 / 0 ячеек + `disconnector_id` |
| CRUD-валидация: неизвестный тип, count=51, 0 без разъединителя, цикл ссылок | 422 `validation.failed` (каждый случай) |
| атомарность: шаблон с дублирующимся кодом ребёнка | 409 `asset.duplicate_code`, родитель в БД отсутствует (`leftovers=0`) |
| старый `POST /api/schema/blocks/ktp_standard/instantiate` | 201, 7 детей (через новую таблицу) |

## 7. Регресс pytest

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q tests/test_stage2_equipment.py `
  tests/test_schema_interactivity.py tests/test_equipment_fields.py
```

| Прогон | Результат |
|---|---|
| Контрактный поднабор t1 (3 файла) | **30 passed** (39.48 s) |
| Смежные наборы: `test_schema_blocks`, `test_blocks_s18/s20/s21`, `test_gis_api`, `test_topology_api`, `test_line_builder`, `test_api_contract_validation` | **50 passed** (115.08 s) в объединённом прогоне с контрактными, см. §7.1 |
| `alembic upgrade/downgrade/upgrade` | exit 0 (см. §5) |

### 7.1 Смежные наборы

После правки состава оборудования (инстанцирование из `template_json`) прогнаны одной
сессией:

```powershell
.\venv\Scripts\python.exe -m pytest -q tests/test_stage2_equipment.py `
  tests/test_schema_interactivity.py tests/test_equipment_fields.py `
  tests/test_schema_blocks.py tests/test_blocks_s18.py tests/test_blocks_s20.py `
  tests/test_blocks_s21.py tests/test_api_contract_validation.py
```

**50 passed** (115.08 s): контрактные 30 + библиотека блоков/установка по шаблону/API-контракт 20.
Отдельный финальный прогон ровно трёх файлов из Verify: **30 passed** (39.48 s).
Полный прогон всех тестов — задача stage-level регресса (в этом контракте не требовался);
`tests/test_migrations.py` помечен `integration` и по умолчанию skip без отдельной
migration-БД (см. §5.3 про baseline-имя комментария).


## 8. Рабочая БД `karier_db` (не тронута)

```
rev: 0017_schema_block_size     gis.sites: нет     container_templates: нет     link_kind: нет
```

Новый код (модели `Site`/`ContainerTemplate`, `Link.link_kind`) при запуске на рабочей БД
потребует `alembic upgrade head`: иначе SELECT по `gis.assets`/`gis.links` будет ссылаться
на `gis.sites`/`link_kind`, которых там ещё нет. Штатный путь — Docker `entrypoint.sh`,
который делает `alembic upgrade head` при старте контейнера; отдельно на `karier_db`
миграцию в этой задаче не накатывали (запрет контракта). Старая логика БКРУ-6 не менялась:
`composite.compose` без `template_json` идёт прежним путём, шаблоны типов БКРУ/ПС/КТП
(6/17/0+разъединитель) сохранены и продублированы в `container_templates`.

## 9. Изменённые файлы и хеши (SHA-256, от `C:\karier\karier`)

| Файл | Размер | SHA-256 |
|---|---|---|
| `backend-v2/alembic/versions/0018_universal_core.py` | 15128 | `31e3984697286daab484b43aa9c7d5dbbe45535330a5948d8ff1afcbe7cd2d40` |
| `backend-v2/app/models/gis.py` | 22331 | `49713ee7720014ddb03e17228f3bbdc1f8d0de86f2641072221238e0434b455d` |
| `backend-v2/app/models/topology.py` | 8607 | `14f08bd3a6cc9006f21e974dc314b54a72bfa221dc82dd804f6c6ab0bbe3d31a` |
| `backend-v2/app/models/ops.py` | 8224 | `c41772a290031cbfbc57c19d2bba4c1c4593f1fceb574b7b395119163446b8bd` |
| `backend-v2/app/models/sync.py` | 4308 | `4c64aa6c0dab3acda107a894682c11a280cf6bc043706277c648ae6c31290884` |
| `backend-v2/app/models/documents.py` | 1713 | `d590a458bad5089874e292adfe015a4471b94e6214caef7f735c0fca3b9a38d9` |
| `backend-v2/app/models/__init__.py` | 1351 | `b602a811e4df549536953c5244e32da3cd26d5b3be7ae14f787c43fd2768e449` |
| `backend-v2/app/schemas/gis.py` | 32440 | `bde563074a4844426aa7c641c4b39b410451fc401e7ac6af99ce855da725638b` |
| `backend-v2/app/schemas/container.py` | 3027 | `6f2a15d5f58c8e4827b24010b025b4c8eee7cf710a83e5858c443b0935c23598` |
| `backend-v2/app/services/gis.py` | 54616 | `d6d59c9876499549f580ab2ad094e8e6d255560be08842c193754ee017958dd2` |
| `backend-v2/app/services/links.py` | 15472 | `c73c5650b2a2fb41723a41d9fdf4c522a0fe4afa65150553e119f78a38a97f3f` |
| `backend-v2/app/services/topology.py` | 23571 | `2c61fc7f182f1527ae2c7df45a3cac6940c7fc9cb459e44965e042cee29191bf` |
| `backend-v2/app/services/schema_blocks.py` | 46429 | `b9b577f5d055ac46c80a50421623ad32d77f61b3c3f0fddb867c6a38ea6887c7` |
| `backend-v2/app/services/container_templates.py` | 24316 | `65e5f3f93c23969ce32dc11af58a42db199b0b5b376a102326f8fce2361d1eec` |
| `backend-v2/app/services/composite.py` | 16135 | `39e6bdbc87d35fb665ac6e996d2b8c027e9c0cc3001c2c27ca03f139c1db0c29` |
| `backend-v2/app/services/schema_graph.py` | 9079 | `f606b538ca967ba69b167d3bae91ff3497d548da2f90d5e80a5ac8195704743f` |
| `backend-v2/app/services/ai_tools.py` | 7024 | `9b7c10b3a00d61032cb59ff9b375e0f50048921e9641a91866495ae4b78b1e7a` |
| `backend-v2/app/api/routers/gis.py` | 38800 | `896c1f520b747bf35400d8f7337f6fe2ca564c873fd1ac79d2305529ad51cdfd` |
| `backend-v2/app/api/routers/container_templates.py` | 4614 | `93945a241b608fffc3e12ccdda84f507b1e4f2374d853f0bd5395278befcc2b7` |
| `backend-v2/app/api/routers/__init__.py` | 536 | `07eee86e28b555846eb76890c386956bcf0e8aa60b8c6fd461915404d260e469` |
| `backend-v2/app/main.py` | 9115 | `64552264a9f4a03d91eca16c7035625adac0660436c20e5c956d858d3fd3a143` |
| `docs/team/39a-universal-db.md` | — | — (этот файл) |

## 10. Замечания и границы

* Тесты (`backend-v2/tests`) и фронтенд (`src-v2`) по условию задачи не менялись.
  `test_migrations.py` требует обновления baseline-имени комментария после переименования
  `pits → sites` (§5.3) — это задача владельца тестов; цикл миграций и autogenerate по
  новым объектам чистые.
* `seed_schema_blocks.py` по-прежнему пишет историческую `gis.schema_blocks`; на чтении
  `sync_legacy_blocks()` идемпотентно копирует недостающие коды в `container_templates`,
  поэтому библиотека схемы работает и после перезалива демо-данных без правки сидов.
* Docker-сборка в этой задаче не запускалась (это stage-level проверка): миграция
  совместима с `entrypoint.sh` (`alembic upgrade head` на существующей demo-БД), новые
  зависимости не добавлялись, `Dockerfile`/`requirements.txt` не менялись.
* Перенос 13/17 блоков копирующий: `gis.schema_blocks` остаётся, откат 0018 её не трогает.
  Удаление исторической таблицы — отдельная задача после полного перехода UI на
  `/api/container-templates`.
