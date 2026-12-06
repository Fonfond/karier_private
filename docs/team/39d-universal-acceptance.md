# Этап 4 «Универсализация ядра»: приёмка (qa_agent)

Дата: 06.12.2026 · попытка: 1 · проверял: `qa_agent` · вердикт: **PASS** (с оговорками §9)
Проверено на `karier_test_db` (backend-v2) и на Docker-стенде compose (`http://127.0.0.1:8080`).
Рабочая `karier_db` приёмкой **не менялась** — осталась на `0017_schema_block_size`.

## 1. Итог по критериям

| Критерий приёмки | Статус | Чем подтверждено |
|---|---|---|
| Хеши `app`/`tests`/`src-v2` до и после совпали; миграции 0018 up→down→up на `karier_test_db`, данные целы; рабочая `karier_db` не тронута | ✅ | §2, §3: SHA-256 трёх областей совпали байт-в-байт (83 / 37 / 121 файл); цикл `upgrade head → downgrade -1 → upgrade head` — rc 0, объекты/порты/связи 5055 / 12967 / 3788 до и после; `karier_db` — 0017, `gis.sites`/`link_kind` там отсутствуют |
| Полный pytest 0 failed (passed ≥ 234), tsc/build/vitest зелёные | ✅ | §4: **249 passed, 3 skipped, 0 failed** (435.61 c); typecheck rc0, build rc0 (523 модуля, 7.29 c), vitest **140 passed / 11 файлов** (2.03 c) |
| Docker: `docker compose build` api+web успешен, `up -d` → все контейнеры healthy, сайт 200, `/api/health/ready=ok`, вход 200 | ✅ | §5: build rc0, up rc0; `api`/`db`/`web` — все `(healthy)`; `GET /` — 200 (1059 B), `/api/health/ready` — `{"status":"ok",…,"database":"ok"}`, `POST /api/auth/login` — 200 |
| Сквозной смоук: «Гребенка» (1+6) → 6 дочерних; старый БКРУ — 6; site-название не «Карьер»; `link_kind` pipe/signal своим цветом (скриншоты) | ✅ | §6–§8: шаблон создан через UI (`Гребенка · 1+6 · 491857`, 3×Кран + 3×Выход), поставлен из «Библиотеки блоков» → parent + **6** детей; старый `POST /api/schema/composite` (bkru) → 201, **6** ячеек `in,out,out,sectional,out,in`; площадка **«Западный №1»**, слова «Карьер» в интерфейсе нет; рёбра pipe — `rgb(34,197,94)`, signal — `rgb(245,165,36)`, легенда «Связи по среде» с теми же цветами; 11 скриншотов в `docs/team/39d-shots/` |
| Отчёт `docs/team/39d-universal-acceptance.md` с вердиктом, скриншотами и оговорками | ✅ | этот файл, §8 (хеши скриншотов), §9 (оговорки) |

**Вердикт: PASS.** Блокирующих дефектов не найдено. Две особенности миграции/совместимости
вынесены в §9 как оговорки (не влияют на работоспособность этапа 4 и старую логику БКРУ-6).

## 2. Хеши исходников до/после приёмки

Считались SHA-256 по всем файлам области (исключены `__pycache__`, `.pytest_cache`,
`node_modules`, `dist`, `*.pyc`, `*.tsbuildinfo`, `.coverage`, `*.log`); агрегат —
SHA-256 от отсортированного списка `путь|sha256`, поэтому важен и состав файлов.
Манифесты до/после: `C:\karier\.tmp\qa4-manifest-*.txt`, сравнение — `qa4-hash-compare.json`.

| Область | Файлов | SHA-256 до | SHA-256 после | Совпало |
|---|---|---|---|---|
| `backend-v2/app` | 83 | `34a48fc0b1b56e869b106d1326a5ecb6fa4329662c914125a50327555be9ef46` | `34a48fc0b1b56e869b106d1326a5ecb6fa4329662c914125a50327555be9ef46` | ✅ |
| `backend-v2/tests` | 37 | `56c0d3edddc0d1b2db8213b329556c415005c308d8d849ac12d2b6bf8a65f9c0` | `56c0d3edddc0d1b2db8213b329556c415005c308d8d849ac12d2b6bf8a65f9c0` | ✅ |
| `src-v2` | 121 | `d93d64587939dd9b7fd6e3f4f08252f9cdc99377af76c6cc7924b7bd554e96d6` | `d93d64587939dd9b7fd6e3f4f08252f9cdc99377af76c6cc7924b7bd554e96d6` | ✅ |

Приёмка не меняла исходники: `app`/`tests`/`src-v2` после прогонов миграций, pytest,
сборки фронтенда и Docker-образов — те же байты. Единственные записи приёмки —
этот отчёт и каталог скриншотов.

## 3. Миграции 0018 и сохранность данных

Команда (как в Verify, но с DSN **тестовой** БД — иначе `alembic` взял бы рабочую
`karier_db` из `backend-v2/.env`; это осознанное отклонение от буквального текста):

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_test_db"
.\venv\Scripts\python.exe -m alembic upgrade head    # 0018 (no-op, rc 0)
.\venv\Scripts\python.exe -m alembic downgrade -1    # 0018 -> 0017 (rc 0)
.\venv\Scripts\python.exe -m alembic upgrade head    # 0017 -> 0018 (rc 0)
.\venv\Scripts\python.exe -m pytest -q               # см. §4
```

Лог: `C:\karier\.tmp\qa4-migrations-pytest.log` (`upgrade_rc=0`, `downgrade_rc=0`,
`upgrade2_rc=0`, `pytest_rc=0`). `alembic upgrade head` после отката снова дал
`Running upgrade 0017_schema_block_size -> 0018_universal_core`.

| Что | До приёмки (0018) | После цикла + pytest (0018) |
|---|---|---|
| `gis.assets` / `gis.asset_ports` / `gis.links` | 5055 / 12967 / 3788 | **5055 / 12967 / 3788** |
| `gis.asset_types` | 23 | 23 |
| `gis.container_templates` | 21 = 3 equipment + 18 schema_block | 20 = 3 equipment + 17 schema_block (см. §9.1) |
| `gis.pits` / `gis.sites` | VIEW / BASE TABLE | VIEW / BASE TABLE |
| `sites.site_type`, `links.link_kind` | есть (0018) | есть (0018) |
| Backfill `links.link_kind` | cable 301 / other 3487 | cable 301 / other 3487 |
| Площадка | `zapadny1`, `site_type=quarry` | `zapadny1`, `site_type=quarry` |
| `pg_get_viewdef('gis.pits')` | — | `SELECT id, code, name, timezone, crs_name, is_active, created_at, updated_at, schema_frame FROM gis.sites` (см. §9.2) |

Отдельный прогон `tests/test_migrations.py` на выделенной `karier_migrations_test`
(создана в t3; `karier_test_db` не затрагивается):

```
TEST_MIGRATION_DATABASE_URL=…/karier_migrations_test pytest -q tests/test_migrations.py
→ 3 passed in 10.98s
```

Это подтверждает: одна голова, полный `upgrade head → downgrade base → upgrade head`,
autogenerate — только известный baseline-дрейф 29 операций (обновление `gis.pits → gis.sites`
из t3).

**Рабочая БД `karier_db` не тронута:** до и после приёмки — ревизия `0017_schema_block_size`,
61 объект, 13 связей, `gis.pits` — BASE TABLE, таблицы `gis.sites` и колонки `link_kind` нет.
Docker-стенд использует **отдельный** контейнер `postgres:18` с named volume, а не локальный
PostgreSQL, поэтому `docker compose up` рабочую БД не затрагивает.

## 4. Полный pytest и фронтенд

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q
```

| Показатель | Значение |
|---|---|
| Результат | **249 passed, 3 skipped, 0 failed**, 700 warnings, **435.61 c (0:07:15)** |
| Собрано | 252 теста (t3 добавил 15 в `tests/test_universal_core.py`) |
| 3 skipped | только `tests/test_migrations.py` — ожидаемый skip без `TEST_MIGRATION_DATABASE_URL`; отдельный прогон с env — 3 passed (§3) |
| Новый файл t3 в прогоне | `tests/test_universal_core.py` — все 15 passed |

`435.61 c` вместо 374.61 c из t3 — из-за параллельно шедшей Docker-сборки; функционально
прогон тот же (249/3/0).

Фронтенд (`src-v2`, лог `C:\karier\.tmp\qa4-frontend.log`):

| Команда | Результат |
|---|---|
| `npm.cmd run typecheck` (`tsc -b --noEmit`) | rc 0 |
| `npm.cmd run build` (`tsc -b && vite build`) | rc 0, 523 модуля, `built in 7.29s`; бандлы `index-CWrZ2pbo.js` 708.30 kB, `SchemaView-DVcGPKaT.js` 388.65 kB |
| `npx.cmd vitest run` | rc 0, **140 passed (140)**, 11 файлов, 2.03 c |

## 5. Docker: сборка, запуск, health, вход

```powershell
cd C:\karier\karier
docker compose build       # rc 0: karier-web 22.9 c, karier-api 176.5 c (pip)
docker compose up -d       # rc 0
docker compose ps          # все healthy
```

| Проверка | Результат |
|---|---|
| `docker compose build` | rc 0; образы `karier-web:latest` `275e759160d8` (77.9 MB), `karier-api:latest` `c8c59ce8a675` (396 MB) |
| `docker compose up -d` | rc 0; `api` и `web` пересозданы и запущены, `db` уже работал |
| `docker compose ps` | `karier-api-1 api Up 12 minutes (healthy)`, `karier-db-1 db Up 16 minutes (healthy)`, `karier-web-1 web Up 12 minutes (healthy) 0.0.0.0:8080->80/tcp` |
| Entrypoint API | в логах: `[entrypoint] alembic upgrade head` → `Running upgrade 0017_schema_block_size -> 0018_universal_core` → `uvicorn` |
| `GET http://127.0.0.1:8080/` | 200, 1059 B (`id="root"`) |
| `GET /api/health/live` | 200 `{"status":"ok"}` |
| `GET /api/health/ready` | 200 `{"status":"ok","service":"karier-api","version":"0.1.0","database":"ok"}` |
| `POST /api/auth/login` (000001/admin) | 200, выдан access-token (321 символ), пользователь `Администраторов Админ Админович`, роль `admin` |
| UI-вход через форму | `/login` → `/`, session-hint `karier-session=1` |

Замечание среды: Docker Desktop был выключен; службу `com.docker.service` поднять без
прав администратора не удалось, но запуск `Docker Desktop.exe` поднял engine 29.9.3.
Сборка скачивала базовые образы и pip-зависимости (сеть ~0.5 МБ/с) — отсюда 3 минуты
на слой `pip install`; повторная сборка идёт из кеша.

## 6. Сквозной смоук на Docker-стенде (UI + API)

Сценарий выполнен на собранном `web` (nginx, `http://127.0.0.1:8080`), вход — реальный
админ `000001/admin` через форму. Данные — в демо-БД compose (не `karier_db`).

### 6.1 Шаблон «Гребенка» 1 + 6 через конструктор UI

* В «Типах» → «Шаблоны контейнеров» открыт конструктор; заполнено:
  название `Гребенка · 1+6 · 491857`, вид **«Блок схемы (библиотека блоков)»**,
  родительский тип **«Гребенка (приёмка)»**, дочерние строки **«Кран (приёмка)» ×3** и
  **«Выход (приёмка)» ×3**;
* предпросмотр: «Родительский объект: Гребенка (приёмка) · 6 дочерних объектов»,
  «Будет создано: «Гребенка (приёмка)» + 6 дочерних объектов»;
* сохранение — success-уведомление «Шаблон … создан и доступен в «Библиотеке блоков» схемы»;
  строка появилась в списке (`Гребенка · 1+6 · 491857`, `grebenka_1_6_491857`, «Блок схемы», детей 6);
* на схеме шаблон появился в «Библиотеке блоков» и установлен кликом; API подтверждает:
  родитель `QA4_GREBENKA-1` и **ровно 6 детей**: `Кран (приёмка)` ×3 + `Выход (приёмка)` ×3;
* скриншоты: `03-template-editor-1plus6.png` (форма+предпросмотр), `04-template-created-row.png`
  (строка в списке), `05-schema-library.png` (библиотека), `06-schema-manifold-placed.png`
  (блок «Гребенка · 1+6 · 491857» с 6 детьми на холсте).

### 6.2 Старый БКРУ — ровно 6 ячеек

`POST /api/schema/composite` (старый путь этапа 2, без нового конструктора) с `type_code=bkru`
вернул 201, `children=6`, `cells[*].cell_kind = [in, out, out, sectional, out, in]`.
На скриншоте `11-bkru-legacy-6.png` блок «БКРУ приёмка D63AB3» развёрнут: «6 ячеек · 0 шин»,
секция 1 — вводная + 2 отходящих + секционная, секция 2 — отходящая + вводная (все 6 строк).
Старая логика БКРУ-6 не изменилась.

### 6.3 Площадка вместо «Карьера»

`GET /api/site` → `{"name":"Западный №1","site_type":"quarry","code":"zapadny1"}`; в шапке,
на дашборде, карте и схеме выводится «Западный №1». `document.body.innerText.includes('Карьер')`
на дашборде — **false**. Вкладка «Площадка» (скриншот `10-site-tab.png`) показывает имя
«Западный №1», тип «Площадка», timezone/CRS и кнопку сохранения; `site_type` по умолчанию
`quarry` остаётся совместимым значением для старых данных, в интерфейсе подписан «Площадка».
Скриншот дашборда: `01-dashboard-site.png`.

### 6.4 Цвета связей по `link_kind`

Через API созданы 4 объекта типа `qa4_accept_node` (универсальный тип без voltage), две связи:
`link_kind=pipe` и `link_kind=signal` (обе 201, `link_type=cable`); `GET /api/topology/graph`
отдаёт эти рёбра с `link_kind=pipe/signal`. В браузере на схеме:

* DOM `.react-flow__edge-path`: 2 ребра, `stroke` = `rgb(34, 197, 94)` (труба) и
  `rgb(245, 165, 36)` (сигнал) — цвета по умолчанию `LINK_KINDS` (`#22C55E`, `#F5A524`);
* легенда «Связи по среде»: Кабель `rgb(76,154,255)`, Труба `rgb(34,197,94)`,
  Воздуховод `rgb(196,161,255)`, Сигнал `rgb(245,165,36)`, Прочее `rgb(159,176,192)`;
* вкладка «Цвета связей» показывает те же 5 видов с hex-полями, превью линий и
  кнопками «Сохранить цвета» / «Вернуть дефолтные» (localStorage `karier-link-kind-colors`,
  значения по умолчанию);
* скриншоты: `07-schema-link-kind-colors.png` (зелёная труба и оранжевый сигнал на холсте),
  `08-schema-legend-link-colors.png` (легенда с цветами), `09-link-colors-tab.png` (палитра).

## 7. Сводка скриншотов

Каталог: `karier/docs/team/39d-shots/` (11 PNG, 1440×900, сняты headless Edge через CDP
против Docker-стенда `http://127.0.0.1:8080`).

| Файл | Что видно | Размер | SHA-256 |
|---|---|---|---|
| `01-dashboard-site.png` | шапка/дашборд: площадка «Западный №1», слова «Карьер» нет | 69600 | `36bab4300675158c9820b72dcaf646bfdfe4de5d22f74b369914766f6ea9cb7b` |
| `02-container-templates.png` | «Типы» → «Шаблоны контейнеров»: список встроенных шаблонов | 116689 | `f992965d5d7daab1424e076c17caef719f0b02e01f6cba106e327b420c2ccd9d` |
| `03-template-editor-1plus6.png` | конструктор: «Гребенка» 1+6, строки Кран×3 + Выход×3, предпросмотр 6 детей | 124593 | `c8a027cad09a98da51ca5fb6a70ec75a8222a7be0db39713df4c847cc335f028` |
| `04-template-created-row.png` | созданная строка `Гребенка · 1+6 · 491857` в списке | 139403 | `4fc672e44b41111512696b07a8f8e5591ae3fc44739f2084473716bc7aca46bc` |
| `05-schema-library.png` | шаблон в «Библиотеке блоков» схемы | 160799 | `f202e5f507a59466afdb6b1af296149993d9c4073d859ea9aed5613524d99edc` |
| `06-schema-manifold-placed.png` | блок «Гребенка · 1+6» установлен, 6 дочерних элементов | 117095 | `b4a092ec28e3bb1fd88f03a5f739a6a1a9307f7cc4ab427c69498defd7f4f072` |
| `07-schema-link-kind-colors.png` | схема: зелёная связь pipe, оранжевая signal | 147448 | `433bb43e7e1038094161eb12eda93e02318bc78f804bf0a3284a32351494e0ca` |
| `08-schema-legend-link-colors.png` | легенда «Связи по среде»: цвета Кабель/Труба/Воздуховод/Сигнал/Прочее | 134354 | `c6948bbc3d2fab7aacbde4bf27b7612885e49757704da2cf0b90544464934bcb` |
| `09-link-colors-tab.png` | вкладка «Цвета связей» с 5 видами и hex-полями | 72410 | `5d2d74ccc1d4298f85a2fe3a21fb8a4ac5bd27b2ef9d0c9d73e84e79d5cefa35` |
| `10-site-tab.png` | вкладка «Площадка»: «Западный №1», тип «Площадка» | 57177 | `9d20634115ec23693d61cbb7f5c4d2288ad7d92c23f6010e356168b0b1031b8d` |
| `11-bkru-legacy-6.png` | старый БКРУ: «6 ячеек», секции 1 и 2, порядок in/out/out/sectional/out/in | 156812 | `466c0350b225367c707f5315e4d2d903e180398bcbcdda80772db5e5c139164b` |

## 8. Изменённые файлы приёмки

| Файл | Примечание |
|---|---|
| `docs/team/39d-universal-acceptance.md` | этот отчёт |
| `docs/team/39d-shots/01…11*.png` | 11 скриншотов, SHA-256 в §7 |

Исходники `backend-v2/app`, `backend-v2/tests`, `src-v2` не менялись — доказано
совпадением хешей §2 (это и есть главный «сторож» приёмки). Рабочая `karier_db` не
менялась (§3). Изменения в демо-БД compose (типы `qa4_*`, объекты «Среда приёмки»,
шаблон «Гребенка», 2 связи, позиции блоков) — это данные стенда, а не исходники и не
рабочая БД.

## 9. Оговорки (не блокируют приёмку)

1. **Кастомные контейнерные шаблоны не переживают downgrade.** До цикла в
   `gis.container_templates` было 21 = 3 equipment + 18 schema_block (18-й — созданный
   в t2 через UI `modul_kip_datchiki_i_zadvizhki`). После `downgrade -1` таблица
   `container_templates` удаляется (это новая таблица 0018), а `upgrade head` заново
   наполняет её из `gis.schema_blocks` (17) + 3 встроенных состава = 20. Для боевого
   отката это ожидаемое поведение, но перед `downgrade` новые шаблоны нужно сохранять
   (экспорт/бэкап), иначе они исчезнут. Базовые объекты/связи/порты при этом целы
   (5055 / 3788 / 12967 до и после).
2. **Представление `gis.pits` не отдаёт `site_type`.** В 0018 представление
   `CREATE VIEW gis.pits AS SELECT * FROM gis.sites` создаётся **до**
   `ALTER TABLE … ADD COLUMN site_type`, поэтому PostgreSQL зафиксировал старый набор
   колонок. Старый код, читающий `gis.pits`/ORM `Pit`, работает; новые поля доступны
   через `gis.sites` и API. Это не ломает совместимость, но `SELECT site_type FROM gis.pits`
   работать не будет — при следующей миграции представление стоит пересоздать
   (`CREATE OR REPLACE VIEW` уже после добавления колонок).
3. **В демо-данных осталась строка «Локальная СК карьера, м»** в `sites.crs_name` и в
   подсказке вкладки «Площадка». Это данные/пояснение про старую СК, а не название
   площадки; `site.name` — «Западный №1», в интерфейсе жёсткого «Карьер» нет (проверено
   `innerText.includes('Карьер') === false`). Переименование CRS — задача данных, не
   приёмки.
4. **Docker-стенд работает на демо-volume**, созданном ранее (9 дней); `db`-контейнер не
   пересоздавался, `api` при старте применил 0017→0018. Это отдельный volume
   `karier_pgdata`, локальная `karier_db` не затронута. В демо-БД остались артефакты
   приёмки (типы `qa4_*`, 4 объекта «Среда приёмки», шаблон «Гребенка», 2 связи,
   перемещённые блоки БКРУ/Гребёнки) — при необходимости демо-данные пересобираются
   `test-db-reset`/`seed_demo`; на проде эти объекты не создавались.
5. **`pytest` 3 skipped** — это `tests/test_migrations.py` без `TEST_MIGRATION_DATABASE_URL`
   (штатное поведение, см. `conftest`/S-3). Цикл миграций отдельно проверен на
   `karier_migrations_test` (3 passed) и вручную на `karier_test_db` (§3).
6. **Docker Desktop был выключен**; служба `com.docker.service` не поднималась без elevated
   прав, engine поднят запуском `Docker Desktop.exe` (29.9.3). Это ограничение окружения,
   не проекта.

## 10. Команды приёмки (сводка)

```powershell
# 1. Миграции + pytest (DSN тестовой БД, рабочая не затрагивается)
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_test_db"
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m alembic downgrade -1
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m pytest -q            # 249 passed, 3 skipped, 0 failed

# 2. Фронтенд
cd C:\karier\karier\src-v2
npm.cmd run typecheck                              # rc 0
npm.cmd run build                                  # rc 0
npx.cmd vitest run                                 # 140 passed

# 3. Docker
cd C:\karier\karier
docker compose build                               # rc 0
docker compose up -d                               # rc 0
docker compose ps                                  # api/db/web healthy

# 4. Миграционные тесты на отдельной БД
cd C:\karier\karier\backend-v2
$env:TEST_MIGRATION_DATABASE_URL = "…/karier_migrations_test"
.\venv\Scripts\python.exe -m pytest -q tests/test_migrations.py   # 3 passed
```
