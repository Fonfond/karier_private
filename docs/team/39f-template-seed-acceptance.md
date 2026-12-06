# 39f. Приёмка сидинга `gis.container_templates` на чистой БД

Дата: 06.12.2026 · попытка: 1 · проверял: `qa_agent` · вердикт: **PASS** (оговорки §7)
Проверено: CI-порядок сидов на **пустой** БД, идемпотентность, API шаблонов,
`test_universal_core.py` + `test_stage2_equipment.py` на свежей БД, полный pytest.
Исходники `backend-v2/app`, `backend-v2/tests`, `src-v2` этой задачей не менялись.

## 1. Итог по критериям

| Критерий приёмки t6 | Статус | Чем подтверждено |
|---|---|---|
| Свежая БД с нуля: миграции → `seed.py` → `seed_gis` → `seed_topology` → `seed_schema_blocks` → `seed_equipment_model`; в `container_templates` есть `bkru`/`substation`/`ktp`; повторный прогон сидов не создаёт дублей | ✅ | §2–§4: пустая БД в изолированном `postgres:18` (порт 55433), миграции 0001→0018 rc0, все 5 сидов rc0; **20** шаблонов = 17 блоков + 3 состава; второй прогон: «создано 0, уже было 3, всего 20», counts 20/17/3, `count(*) = count(distinct code) = 20`, assets 27 и links 25 не изменились |
| `test_universal_core.py` и `test_stage2_equipment.py` на этой БД — все зелёные (404 отсутствуют) | ✅ | §5: на свежей БД **28 passed**, 580 warnings, 14.68 c, exit 0; API-проверка §4: все `/api/container-templates*` — 200/201, ни одного 404 |
| Полный `pytest -q`: 0 failed, passed ≥249; рабочая `karier_db` не тронута | ✅ | §6: **249 passed, 3 skipped, 0 failed**, 404.60 c, exit 0; рабочая `karier_db` только читалась, до/после — `0018`, 61 объект, 13 связей (см. §8) |
| Отчёт `docs/team/39f-template-seed-acceptance.md` с вердиктом и доказательствами (counts, лог) | ✅ | этот файл + 6 логов в `docs/team/39f-logs/` (SHA-256 в §9) |

**Вердикт: PASS.** CI-регресс «на чистой БД `/api/container-templates/bkru` → 404»
не воспроизводится: сиды создают все встроенные составы, повторный запуск идемпотентен,
тесты и API зелёные. Оговорки — в §7 (в основном про состояние рабочей БД до t6,
а не про сам фикс).

## 2. Методика: изолированная scratch-БД

Чтобы не трогать ни рабочую `karier_db`, ни общую `karier_test_db`, поднят отдельный
PostgreSQL 18 в Docker:

```powershell
docker run -d --name karier-t6-pg `
  -e POSTGRES_USER=karier_user -e POSTGRES_PASSWORD=ci-password `
  -e POSTGRES_DB=karier_test_db `
  -p 127.0.0.1:55433:5432 postgres:18
# DSN scratch: postgresql+psycopg://karier_user:ci-password@127.0.0.1:55433/karier_test_db
```

База создана **пустой** (`POSTGRES_DB` только заводит пустую БД); имя `karier_test_db`
выбрано специально: `tests/conftest.py` жёстко разрешает только это имя, поэтому так
можно прогнать настоящие pytest-тесты на свежей БД, не подменяя общую. После проверки
контейнер удалён, на сервере не осталось ни БД, ни контейнера.

## 3. Сборка с нуля в порядке CI

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:ci-password@127.0.0.1:55433/karier_test_db"
python -m alembic upgrade head
python seed.py
python seed_gis.py
python seed_topology.py
python seed_schema_blocks.py
python -m app.seed_equipment_model
```

Лог: `docs/team/39f-logs/01-seed-first.log` (exit 0 на каждом шаге).

| Шаг | Результат |
|---|---|
| `alembic upgrade head` | rc 0, прошёл весь путь `0001_sprint1_auth → … → 0017_schema_block_size → 0018_universal_core` (БД была пустой) |
| `seed.py` | rc 0; админ/оператор, MFA оператора (scratch-секрет), роли |
| `seed_gis.py` | rc 0; площадка «Западный №1» (`zapadny1`), подложка 2048×1152, **15 типов**, **16 объектов** |
| `seed_topology.py` | rc 0; всего **27 объектов**, **3 линии**, **25 связей** |
| `seed_schema_blocks.py` | rc 0; `Библиотека блоков готова: 17 шаблонов`; `Контейнерные шаблоны: перенесено блоков 17, встроенных составов создано 3 (substation,bkru,ktp), уже было 0, всего 20` |
| `app.seed_equipment_model` | rc 0; `шаблонов БКРУ/ПС/КТП: 3`, `составов в container: создано 0, уже было 3`, полей типов +19 |

### 3.1 Состояние после первого сида

| Проверка | Значение |
|---|---|
| `gis.schema_blocks` | **17** |
| `gis.container_templates` всего | **20** |
| — `kind='schema_block'` | **17** |
| — `kind='equipment'` | **3**: `bkru`, `ktp`, `substation` |
| `bkru` | meta `cells=6`, шаблон — 6 ячеек `in,out,out,sectional,out,in` |
| `substation` | meta `cells_per_section=17`, `section_count=2` → 34 ребёнка |
| `ktp` | meta `cells=0`, `disconnector` присутствует → 0 ячеек + 1 разъединитель |
| `gis.assets` / `gis.lines` / `gis.links` | 27 / 3 / 25 |

Это ровно тот набор, которого не хватало на чистой БД до t5: `/api/container-templates/bkru`
теперь не 404, а 200.

## 4. Идемпотентность: повторный прогон всех сидов

Лог: `docs/team/39f-logs/02-seed-second.log`.

Повторно выполнены **все** сиды в том же порядке (`seed.py → seed_gis → seed_topology →
seed_schema_blocks → seed_equipment_model`), все rc 0.

| Проверка | До второго прогона | После второго прогона |
|---|---|---|
| `container_templates` всего | 20 | **20** |
| — `schema_block` | 17 | **17** |
| — `equipment` | 3 | **3** |
| `count(distinct code)` | 20 | **20** (дублей нет) |
| `gis.assets` / `gis.lines` / `gis.links` | 27 / 3 / 25 | **27 / 3 / 25** |
| Вывод `seed_schema_blocks` | — | `перенесено блоков 0, встроенных составов создано 0 (—), уже было 3, всего 20` |
| Вывод `seed_equipment_model` | — | `составов в container: создано 0, уже было 3`; остальные счётчики 0 |
| `seed_topology` | — | `новых связей : 0` |

Повторный прогон не создаёт ни шаблонов, ни объектов, ни связей — фикс идемпотентен.

## 5. API на свежей БД

Проверка `fastapi.testclient.TestClient` с `DATABASE_URL` на scratch-БД
(лог: `docs/team/39f-logs/03-api-check.log`):

| Запрос | Результат |
|---|---|
| `POST /api/auth/login` (000001/admin) | **200**, токен выдан |
| `GET /api/container-templates` | **200**, `total=20`; есть `bkru`, `substation`, `ktp` |
| `GET /api/container-templates/bkru` | **200**, `kind=equipment`, `children_count=6` |
| `GET /api/container-templates/substation` | **200**, `kind=equipment`, `children_count=34` |
| `GET /api/container-templates/ktp` | **200**, `kind=equipment`, `children_count=0`, `has_disconnector=true` |
| `GET /api/schema/blocks` | **200**, 17 блоков (старая библиотека совместима) |
| `POST /api/container-templates/bkru/instantiate` | **201**, `children=6` |
| `POST /api/container-templates/substation/instantiate` | **201**, `children=34` |
| `POST /api/container-templates/ktp/instantiate` | **201**, `children=1`, `disconnector_id` заполнен |

Ни одного 404 на `/api/container-templates*` — исходный CI-регресс не воспроизводится.

## 6. Тесты

### 6.1 Целевые файлы на свежей БД

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = $env:TEST_DATABASE_URL = "postgresql+psycopg://karier_user:ci-password@127.0.0.1:55433/karier_test_db"
.\venv\Scripts\python.exe -m pytest -q tests/test_universal_core.py tests/test_stage2_equipment.py
```

Лог: `docs/team/39f-logs/04-pytest-targets-scratch.log`.

**28 passed, 580 warnings, 14.68 c, exit 0.** Это 15 тестов `test_universal_core.py`
(гребёнка 1+6, БКРУ-6, ПС-17, sites/link_kind, универсальные атрибуты) + 13 тестов
`test_stage2_equipment.py` (БКРУ/ПС/КТП, переключения, кабельный учёт) — все на БД,
собранной **только** миграциями и сидами. 404/падений по отсутствию шаблонов нет.

### 6.2 Полный pytest

```powershell
cd C:\karier\karier\backend-v2
# без DATABASE_URL/TEST_DATABASE_URL — conftest берёт DSN из tests/.env.test (karier_test_db)
.\venv\Scripts\python.exe -m pytest -q
```

Лог: `docs/team/39f-logs/05-pytest-full.log`.

**249 passed, 3 skipped, 0 failed, 699 warnings, 404.60 c (0:06:44), exit 0.**
252 собранных теста, 3 skip — только `tests/test_migrations.py` без
`TEST_MIGRATION_DATABASE_URL` (штатное поведение S-3; цикл миграций проверялся отдельно
в t4/t3). Требование «passed ≥ 249» выполнено ровно.

## 7. Оговорки

1. **Рабочая `karier_db` на момент старта t6 уже была на `0018`** — её миграцию накатил
   другой процесс команды в 20:29 (это же отмечено в §6 отчёта t5). Снимок на старте t6:
   `rev=0018_universal_core`, assets **61**, links **13**, `gis.sites` и `link_kind` есть,
   `container_templates` **31** (17 блоков + 14 составов, все созданы в 20:29:27).
   t6 **не выполнял запись в рабочую БД**: все команды шли с явным DSN scratch/тестовой
   БД, к `karier_db` были только read-only `SELECT`. После t6: `rev=0018`, assets **61**,
   links **13** — те же значения. Для команды это важно: заявленное в t4 «рабочая БД
   осталась на 0017» уже не соответствует действительности (до t6), но на данные t6 это
   не влияет — сами данные (объекты/связи) не изменились.
2. **Почему полный pytest шёл на общей `karier_test_db`, а не на scratch.** `conftest.py`
   жёстко разрешает только имя `karier_test_db`, поэтому полноценный pytest на другой
   БД невозможен без правки тестов (out of scope). Целевые файлы t6 прогнаны **на
   свежей** БД (у неё то же имя, но отдельный сервер/порт 55433), а полный набор — по
   штатной команде Verify на `karier_test_db` (демо-данные, как в t4). CI-прогон полного
   набора на чистой БД дополнительно исключает 4 теста, зависящих от демо-дампа
   (`test_legend_lists_used_symbols`, `test_simple_blocks_available`,
   `test_graph_nodes_have_schema_symbols`, `test_media_list_by_asset`); в контракте t6
   таких deselect'ов нет, поэтому полный прогон выполнялся на штатной тестовой БД.
3. **Scratch-БД эфемерная** (контейнер `karier-t6-pg` на 55433) и после проверки удалена;
   в репозитории остались только текстовые логи `docs/team/39f-logs/`. В логе `seed.py`
   присутствует TOTP-секрет **scratch-оператора** — это одноразовые данные тестовой БД,
   не секрет стенда.
4. **Общая `karier_test_db` после t6** осталась в рабочем состоянии: `0018`,
   assets 5055, links 3788, `container_templates` 20 (17+3), distinct 20 — полный pytest
   не оставил мусора сверх штатной уборки conftest.

## 8. Состояние БД (до/после)

Из `docs/team/39f-logs/06-db-snapshots.log`:

| БД | Ревизия | assets | links | templates | equipment | distinct codes |
|---|---|---|---|---|---|---|
| рабочая `karier_db` (старт t6, read-only) | 0018 | 61 | 13 | 31 | 14 | 31 |
| рабочая `karier_db` (после t6) | 0018 | 61 | 13 | 31 | 14 | 31 |
| общая `karier_test_db` (после полного pytest) | 0018 | 5055 | 3788 | 20 | 3 | 20 |
| scratch (свежая, после сидов + API + тестов) | 0018 | 71 | 25 | 20 | 3 | 20 |

Scratch-БД создана и удалена в рамках t6; рабочая и общая тестовая БД не удалялись,
не пересоздавались и не наполнялись этой задачей.

## 9. Изменённые файлы, логи и хеши (SHA-256, от `C:\karier\karier`)

| Файл | Размер | SHA-256 |
|---|---|---|
| `docs/team/39f-logs/01-seed-first.log` | 6746 | `f4abc0adb1296f50bdcef7007b0424b4f31fb232dff1804ec5d01fe2e36307bb` |
| `docs/team/39f-logs/02-seed-second.log` | 3348 | `0537c24467eea2254dae5c7cab8a70bbdfc55c04041ef698089258be7f2ac218` |
| `docs/team/39f-logs/03-api-check.log` | 1831 | `efabc80a2c7067d2ee0db701a6909d5cccc9b58291595ac54b6079102daa346d` |
| `docs/team/39f-logs/04-pytest-targets-scratch.log` | 3581 | `d789619cdb7a5b419b3a5705af34c9d5499f1873c3524bd1b8165ba59286268a` |
| `docs/team/39f-logs/05-pytest-full.log` | 4427 | `971dbdce19efdd3f40415a14078c50eb846e3815a267c848320d9c257bb63e35` |
| `docs/team/39f-logs/06-db-snapshots.log` | 454 | `17e1b11a43654ad87998895e2069107b9d84d4300755176ed092c0c400bdae68` |
| `docs/team/39f-template-seed-acceptance.md` | — | — (этот файл) |

`backend-v2/app`, `backend-v2/tests`, `src-v2` в t6 не менялись (in scope — только отчёт
и логи). Изменения t5 (3 файла `app/seed`, отчёт 39e) не перепроверялись на предмет
правок — они были входными данными.

## 10. Команды приёмки

```powershell
# 1. Свежая scratch-БД (Docker postgres:18, 127.0.0.1:55433, пустая karier_test_db)
docker run -d --name karier-t6-pg -e POSTGRES_USER=karier_user -e POSTGRES_PASSWORD=ci-password \
  -e POSTGRES_DB=karier_test_db -p 127.0.0.1:55433:5432 postgres:18
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:ci-password@127.0.0.1:55433/karier_test_db"
python -m alembic upgrade head
python seed.py; python seed_gis.py; python seed_topology.py; python seed_schema_blocks.py
python -m app.seed_equipment_model
# повтор всех сидов — идемпотентность

# 2. Целевые тесты на свежей БД
$env:TEST_DATABASE_URL = $env:DATABASE_URL
python -m pytest -q tests/test_universal_core.py tests/test_stage2_equipment.py   # 28 passed

# 3. Полный pytest на штатной karier_test_db (Verify)
Remove-Item Env:DATABASE_URL, Env:TEST_DATABASE_URL
python -m pytest -q                                                              # 249 passed, 3 skipped, 0 failed

# 4. Уборка
docker rm -f karier-t6-pg
```
