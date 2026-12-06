# Этап 4 «Универсализация ядра»: тесты (qa_agent)

Дата: 06.12.2026 · попытка: 1 · база: `karier_test_db` (ревизия `0018_universal_core`)
Рабочая `karier_db` **не менялась** — осталась на `0017_schema_block_size`, `gis.pits` там
по-прежнему базовая таблица, `gis.sites`/`link_kind`/`container_templates` отсутствуют.

## 1. Итог

| Критерий приёмки t3 | Статус | Чем подтверждено |
|---|---|---|
| «Сантехническая гребенка»: шаблон (1 родитель + 6 детей «Кран/Выход») через API → на схеме ровно 6 детей нужных типов | ✅ | §2.1: `POST /api/container-templates` (`children_count=6`) → `POST /api/container-templates/{code}/instantiate` (`children=6`, `child_ids=6`); в БД `Counter{Кран:3, Выход:3}`, `cell_no=1…6`; `GET /api/assets/{id}/children` — 6 |
| Регресс электрики: БКРУ через новый механизм — ровно 6 ячеек `in,out,out,sectional,out,in`; ПС 17/секция без изменений | ✅ | §2.2: шаблон `bkru` → 6 детей, `cell_kind=[in,out,out,sectional,out,in]`, `section_no=[1,1,1,1,2,2]`; старый `POST /api/schema/composite` — те же 6 ячеек и секции 4+2; `substation` → 34 = 2×17, в каждой секции `1 in + 15 out + 1 sectional` |
| Валидация: неизвестный тип, count 0/51, цикл/сам в себя → 4xx с понятным текстом; viewer/оператор — 403 | ✅ | §2.3: 422 `validation.failed` с текстами «Тип ребёнка не найден…», «Ноль детей допустим только для КТП…», «Количество детей должно быть от 0 до 50», «…не может ссылаться сам на себя (в т.ч. через вложенность)»; `operator`/`viewer` при создании — 403 `perm.denied`, чтение — 200 |
| Обратная совместимость sites; site_type; link_kind default cable, API pipe/air/signal, backfill | ✅ | §2.4: `pg_class.relkind`: `pits='v'`, `sites='r'`; `count(gis.pits)=count(gis.sites)`; `Pit is Site`; старые `/api/assets`, `/api/topology/graph`, `/api/map/layers/active` — 200, `pit_id == site_id`; `site_type NOT NULL DEFAULT 'quarry'`, PATCH `plant`→`quarry`; `link_kind` default `cable`, pipe/air/signal — 201 и возвращаются, PATCH→`other`, граф отдаёт `link_kind`; backfill по `link_type` без расхождений |
| Универсальные атрибуты: тип без voltage = 201; электрические типы как раньше | ✅ | §2.5: тип с `fields=[]`, `required_attrs=[]`, `attr_schema={}` → 201, объект → 201 (`attrs={}`); 6 кВ ↔ 0,4 кВ кабелем — 422 `link.voltage_mismatch`, та же пара `pipe` — 201 |
| Миграционный baseline под sites + цикл с `TEST_MIGRATION_DATABASE_URL` | ✅ | §3: в `tests/test_migrations.py` baseline-комментарий `gis.pits` → `gis.sites` (0018); `pytest tests/test_migrations.py` с отдельной БД — **3 passed** (upgrade→downgrade base→upgrade head, autogenerate — только известный дрейф 29 операций, нового нет) |
| Полный `pytest -q`: 0 failed, passed ≥ 234; отчёт с хешами | ✅ | §4, §5: **249 passed, 3 skipped, 0 failed** (374.61 c); пропущены ровно 3 migration-теста без env, отдельный прогон с env — 3 passed; SHA-256 в §5 |

## 2. Новый файл `backend-v2/tests/test_universal_core.py` (15 тестов)

Все данные создаются через API и убираются после теста: объекты/связи/типы — штатной
фикстурой `isolate_created_rows` из `conftest.py`, контейнерные шаблоны — локальной
автофикстурой `cleanup_container_templates` (таблицы `gis.container_templates` в общем
списке уборки нет). Коды шаблонов — префикс `qa4-`; после полного прогона в БД
`qa4-%` шаблонов **0**, `qa4_*` типов и `QA4*` объектов — **0**.

### 2.1 Сантехническая гребенка (универсальность механизма)

`test_plumbing_manifold_template_creates_exactly_six_children`

* созданы типы `qa4_tap_*` («Кран (QA4)»), `qa4_outlet_*` («Выход (QA4)») и
  родительский `qa4_manifold_*` («Гребенка (QA4)») — все без voltage/полей;
* шаблон `kind=equipment`, `parent_type_id` = тип гребенки, `template_json` v2:
  одна секция, `type_code=tap count=3` + `type_code=outlet count=3`;
* `POST /api/container-templates` → 201, `children_count=6`, `parent_type_code` совпал;
* `POST /api/container-templates/{code}/instantiate` (x=320, y=180) → 201,
  `children=6`, `len(child_ids)=6`, `kind=equipment`;
* в БД у родителя ровно 6 живых детей: `Counter{qa4_tap_*: 3, qa4_outlet_*: 3}`,
  `cell_no` = 1…6; `GET /api/assets/{asset_id}/children` — 6 записей.

Это доказывает, что механизм не привязан к электрике: любые типы справочника
(сантехника/КИП) собираются тем же конструктором и той же атомарной установкой.

### 2.2 Регресс электрики: БКРУ-6 и ПС 17/секция

| Тест | Проверка |
|---|---|
| `test_bkru_container_template_creates_six_cells_in_contract_order` | шаблон `bkru` (из миграции 0018): `kind=equipment`, `children_count=6`; instantiate → `children=6`; в БД `cell_kind=[in,out,out,sectional,out,in]`, `section_no=[1,1,1,1,2,2]`, `cell_no=[1…6]`, все дети типа `cell` |
| `test_legacy_composite_bkru_is_unchanged` | старый путь `POST /api/schema/composite` (type_code=`bkru`): 201, `children=6`, те же `cell_kind`, 2 секции с 4 и 2 ячейками — прежняя логика БКРУ-6 не тронута |
| `test_ps_substation_template_keeps_seventeen_cells_per_section` | шаблон `substation`: `children_count=34`, в `template_json` `cells_per_section=17`; instantiate → 34; по секциям 17+17, в каждой `in=1,out=15,sectional=1` |

### 2.3 Валидация шаблонов и права

| Тест | Ожидание (фактически) |
|---|---|
| `test_template_rejects_unknown_child_type` | `type_code=qa4_no_such_type` → 422 `validation.failed`, detail содержит «Тип ребёнка не найден» |
| `test_template_rejects_zero_and_too_many_children` | `count=0` без разъединителя → 422 «Ноль детей допустим только для КТП…»; `count=51` → 422 «Количество детей должно быть от 0 до 50» |
| `test_template_rejects_self_and_mutual_cycle` | шаблон со ссылкой на свой `code` → 422 «…не может ссылаться сам на себя»; два шаблона со встречными `template_code` (второй — через `PATCH`) → 422 с текстом про ссылку на себя/циклическую вложенность |
| `test_operator_and_viewer_cannot_create_templates[operator\|viewer]` | `POST /api/container-templates` токеном роли `operator`/`viewer` → 403 `perm.denied`; `GET /api/container-templates` теми же токенами → 200 (чтение библиотеки разрешено) |

Все ответы — `application/problem+json` с `status`, машинным `code` и непустым
русским `detail` (проверяется общим `_problem()`).

### 2.4 Площадки и универсальные связи

`test_sites_view_and_old_orm_read_compatibility`:

* `GET /api/site` → 200, `site_type=quarry` (значение из допустимых), `GET /api/sites` → 200;
* `pg_class.relkind`: `gis.pits = 'v'` (VIEW), `gis.sites = 'r'` (BASE TABLE);
  `pg_get_viewdef('gis.pits')` ссылается на `sites`; `count(gis.pits) == count(gis.sites)`;
* `information_schema.columns`: `site_type` — `NOT NULL`, default содержит `quarry`,
  строк с `site_type IS NULL` нет;
* старый ORM: `from app.models import Pit, Site` → `Pit is Site`, `select(Pit)` и
  `select(Site)` дают одинаковый набор id;
* старые пути `GET /api/assets/{id}` (у объекта `pit_id == site_id == id площадки`),
  `/api/topology/graph`, `/api/map/layers/active` — 200.

`test_site_type_can_be_changed_by_admin`: `PATCH /api/site {"site_type":"plant"}` → 200,
значение видно в `GET /api/site` и в `gis.sites.site_type`; `bogus` → 422;
в `finally` тип площадки возвращён к исходному (`quarry`).

`test_links_link_kind_default_and_universal_kinds`:

* связь без `link_kind` → 201, ответ `link_kind=cable`, `link_type=cable` (прежнее поведение);
* явные `pipe`, `air`, `signal` (при `link_type=cable`) → 201, поле возвращается;
  `GET /api/links?link_kind=pipe|air|signal` находит каждую;
* `PATCH /api/links/{id} {"link_kind":"other"}` → 200, значение сохраняется;
* `GET /api/topology/graph`: рёбра созданных связей отдают `link_kind` (`pipe`, `air`,
  `other` после PATCH) — схема/легенда получают вид связи.

`test_links_link_kind_backfill_matches_link_type` (на seeded-связях, после уборки тестовых):

* `links.link_kind` — `NOT NULL DEFAULT 'cable'`, CHECK `ck_links_link_kind` существует;
* группировка `link_type × link_kind`: `busbar/cable 5`, `cable/cable 150`,
  `internal/other 3487`, `jumper/cable 35`, `overhead/cable 111` — всего 3788 связей;
* для каждого старого вида выполняется правило backfill (`cable/jumper/busbar/overhead → cable`,
  остальное → `other`), `link_kind IS NULL` — 0 строк, неизвестных `link_type` — 0.

### 2.5 Универсальные атрибуты и электричество

`test_asset_type_without_voltage_created_201`:

* `POST /api/asset-types` с `fields=[]`, `attr_schema={}`, `required_attrs=[]`,
  `port_template` без voltage → **201**; ответ: `fields=[]`, `required_attrs=[]`,
  `attr_schema={}`, ни одного поля с `voltage` в коде;
* `POST /api/assets` такого типа → **201**, `attrs={}` (обязательных захардкоженных
  электрических полей нет);
* `GET /api/asset-types?with_fields=1` подтверждает те же пустые поля у сохранённого типа.

`test_electrical_types_still_reject_voltage_mismatch`:

* типы 6 кВ и 0,4 кВ с портами `IN-1`/`OUT-1` и `voltage_kv`;
* кабель 6 кВ → 6 кВ: 201 `link_kind=cable` (электрика работает);
* кабель 6 кВ → 0,4 кВ: 422 `link.voltage_mismatch` (прежняя защита сохранена);
* та же пара портов с `link_kind=pipe`: 201 (универсальная связь не блокируется
  напряжением — как заявлено в t1).

## 3. Миграционный baseline (`tests/test_migrations.py`)

В 0018 таблица `gis.pits` переименована в `gis.sites`; комментарий таблицы переехал
вместе с ней, поэтому autogenerate отдаёт `remove_table_comment:gis.sites`, а не
`gis.pits`. Обновлён **только** список `KNOWN_REMOVED_TABLE_COMMENTS`:

```diff
     "gis.map_layers",
-    "gis.pits",
+    # 0018_universal_core: gis.pits переименована в gis.sites, комментарий таблицы
+    # переехал вместе с ней; gis.pits теперь представление и в модели не описано.
+    "gis.sites",
     "gis.schema_blocks",
```

`BASELINE_OPS_COUNT = 29` не менялся (4 remove_index + 2 add_fk + 23 table_comment);
новых расхождений по `site_type`, `link_kind`, индексам, CHECK-ам и
`gis.container_templates` нет.

Прогон на отдельной базе `karier_migrations_test` (создана владельцем `karier_user`
через `postgres`, база `karier_test_db` не затрагивалась):

```powershell
$env:TEST_MIGRATION_DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_migrations_test"
.\venv\Scripts\python.exe -m pytest -q tests/test_migrations.py
```

| Тест | Результат |
|---|---|
| `test_single_alembic_head` | passed (0.74 c) |
| `test_upgrade_downgrade_upgrade` | passed (5.48 c): upgrade head → downgrade base → upgrade head |
| `test_autogenerate_has_only_known_drift` | passed (2.12 c): только baseline 29 операций, новых нет |
| Итого | **3 passed**, 9.22 c |

## 4. Полный регресс pytest

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q
```

| Показатель | Значение |
|---|---|
| Собрано тестов | 252 (было 237 до этого файла) |
| Результат | **249 passed, 3 skipped, 0 failed**, 374.61 c (6:14) |
| Пропуски | ровно 3 теста `tests/test_migrations.py` — ожидаемый skip без `TEST_MIGRATION_DATABASE_URL`; отдельный прогон с env — 3 passed (§3) |
| Новый файл отдельно | **15 passed**, 17.08 c |

Медленные места полного прогона — существующие тесты блоков/схемы
(`test_blocks_s18`, `test_schema_blocks`, PDF), новый файл в топе — только
`test_links_link_kind_default_and_universal_kinds` (7.04 c, создание 8 объектов и 4 связей).

## 5. Проверка состояния БД после прогонов

| Что | `karier_test_db` | `karier_db` (рабочая) |
|---|---|---|
| Ревизия | `0018_universal_core` | `0017_schema_block_size` (не менялась) |
| `gis.pits` / `gis.sites` | VIEW / BASE TABLE | BASE TABLE `pits`, `sites` нет |
| `gis.assets` / `gis.links` / `gis.asset_types` | 5055 / 3788 / 23 | — (не трогали) |
| `gis.container_templates` | 3 equipment (`bkru`, `substation`, `ktp`) + 18 schema_block | таблицы нет |
| Остатки QA4 | шаблонов `qa4-%` — 0, типов `qa4_*` — 0, объектов `QA4*` — 0 | — |
| Площадка | `zapadny1`, `site_type=quarry` (тип восстановлен после PATCH-теста) | — |

## 6. Изменённые файлы и хеши (SHA-256, от `C:\karier\karier`)

| Файл | Размер | SHA-256 |
|---|---|---|
| `backend-v2/tests/test_universal_core.py` | 31879 | `75c05f45ab735641f2b5385d910031f30b1caedf1d5113ad6ef1f71cfda5cc80` |
| `backend-v2/tests/test_migrations.py` | 14323 | `ea50d60de3f39362c190622dadb87c0e4ffaf80f1e7bca380423b67dc3f53afe` |
| `docs/team/39c-universal-tests.md` | — | — (этот файл) |

Границы: `backend-v2/app` и `src-v2` в этой задаче не менялись (out of scope);
вне тестов изменён только этот отчёт. Все проверки выполнены на `karier_test_db`
(и отдельной `karier_migrations_test` для цикла миграций), рабочая `karier_db`
не открывалась на запись и осталась на 0017.
