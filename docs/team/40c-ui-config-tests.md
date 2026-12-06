# 40c — Этап 5 «Динамический UI»: API-тесты конфигурации модулей (qa_agent)

**Задача:** t3 — закрепить тестами API `GET/PUT /api/ui/config`: дефолты, сохранение,
права, валидация, аудит, per-site хранение.
**Дата:** 06.12.2026.
**Исполнитель:** qa_agent (attempt `79eecbbc-dd6b-4ff2-927b-0eb7f87c4cb5`).
**Зависимости:** t1 (db_agent — миграция 0019 и API, отчёт `40a-ui-config-db.md`),
t2 (ui_agent — feature-flags фронтенда, отчёт `40b-dynamic-ui.md`).

Изменён только `backend-v2/tests/test_ui_config.py`; приложение (`app/`), миграции
и фронтенд (`src-v2/`) не менялись. Все проверки — на `karier_test_db`.

---

## 1. Что покрыто тестами

Новый файл `backend-v2/tests/test_ui_config.py` — 6 тестов, 598 строк.
Каждый acceptance-пункт задачи закреплён отдельным тестом:

| # | Тест | Что проверяет |
|---|------|----------------|
| 1 | `test_get_config_default_all_enabled` | `GET` при `ui_modules = {}` → все 9 модулей `enabled=true`; `version=1`, непустой `catalog_version`, `has_overrides=false`; `site` = активная площадка; в `modules`/`items` ровно 9 известных id в порядке `sort_order`, без «лишних» ключей; группы `modules` (6) и `asset_tabs` (3); повторный `GET` отдаёт идентичный документ (форма стабильна); в БД остаётся `{}` |
| 2 | `test_put_admin_persists_flags_and_writes_audit` | `PUT` админом `{lighting_masts:false, cables:false}` → 200, `changed=true`, точный `changed_modules` с `from/to`; `GET` возвращает те же флаги по всем полям; в JSONB лежит полный resolved-снимок (9 ключей), partial-семантика сохранена; `audit.audit_log` содержит **ровно одно** `ui.config_updated` с `actor_id`/`actor_tab_no=000001`/`actor_role=admin`, `entity=ui_config`, `entity_id=site.id`, `payload.changed/before/after`, русский `detail`; повторный идентичный `PUT` → `changed=false`, `changed_modules={}`, новой записи аудита нет (идемпотентность); `UPDATE` строки аудита падает по триггеру `append-only`, исходная строка не изменилась |
| 3 | `test_put_forbidden_for_operator_and_viewer` | `GET` доступен обоим (any auth), `PUT` — **403** `perm.denied` оператору (реальный вход `000002`: пароль + TOTP) и viewer; конфигурация не меняется ни в API, ни в БД (`{}`), `ui.config_updated` не пишется; отказы попадают в аудит `perm.denied` с корректными акторами (operator/viewer) |
| 4 | `test_put_validation_rejects_unknown_and_non_boolean` | Неизвестный id → **422** `ui.unknown_module`, текст «Неизвестные модули интерфейса: teleport», `fields={"modules.teleport": "Неизвестный модуль"}`; смешанный запрос `{lines:false, teleport:true}` атомарен — валидный флаг не применяется; не-boolean (`"false"`, `0`, `null`) → **422** `validation.failed`, поле `modules.lighting_masts`, русский текст «ожидается да/нет»; после отказов конфиг дефолтный, записей `ui.config_updated` нет |
| 5 | `test_config_is_stored_per_site_and_default_for_new_site` | Вторая площадка (создаётся в тесте, удаляется в `finally`) без конфига → дефолт «всё включено», `has_overrides=false`; `PUT ?site_id=…` выключает `defects` только у неё; активная площадка остаётся дефолтной; `GET` по каждой площадке независим; в БД у активной `{}`, у второй — полный снимок с `defects=false`; несуществующий `site_id` → **404** `resource.not_found` |
| 6 | `test_ui_config_requires_auth_and_old_endpoints_intact` | `GET /api/ui/config` без токена → **401** `auth.unauthorized`; старые эндпоинты (`/api/site`, `/api/sites`, `/api/assets`, `/api/topology/graph`, `/api/map/layers`, `/api/audit`, `/api/me`) отвечают 200; конфиг ссылается на ту же площадку, что `/api/site` |

Дополнительно в тесте 2 проверяется соответствие `GET`/`PUT` по всем полям ответа
(`version`, `catalog_version`, `site`, `modules`, `items`, `groups`, `has_overrides`),
а в тесте 4 — отсутствие частичного применения невалидного запроса.

## 2. Изоляция тестов (важно)

`conftest.py` намеренно **не чистит `gis.sites`** (там seeded-площадка), поэтому
модуль сам заботится о состоянии:

* autouse-фикстура `restore_site_ui_modules` снимает snapshot `ui_modules` **всех**
  площадок до теста и возвращает его в teardown (срабатывает и при падении теста);
* временная вторая площадка создаётся фикстурой `extra_site` и удаляется в `finally`;
* реальный TOTP-вход оператора в тесте 3 снимает replay-защиту до и **после**
  проверки, чтобы не «съедать» TOTP-окно соседним тестам (`test_undo_restore`
  тоже входит оператором);
* записи `audit.audit_log` не удаляются и не изменяются — журнал append-only;
  проверки ищут только строки с `id > snapshot max(id)`, чтобы не зависеть от
  предыдущих прогонов.

Проверено после прогонов: в `karier_test_db` снова ровно одна площадка
`zapadny1` с `ui_modules = {}`, лишних площадок нет.

## 3. Результаты прогонов

Команды — из `C:\karier\karier\backend-v2` (venv проекта, `karier_test_db`):

```
.\venv\Scripts\python.exe -m pytest -q tests/test_ui_config.py
6 passed, 570 warnings in 4.72s

.\venv\Scripts\python.exe -m pytest -q
255 passed, 3 skipped, 716 warnings in 377.79s (0:06:17)
```

* `tests/test_ui_config.py`: **6 passed, 0 failed** (verbose: все шесть `PASSED`);
* полный регресс: **255 passed, 3 skipped, 0 failed** — это baseline 249 passed
  из t1/t2 плюс 6 новых тестов; снижения покрытия нет, старые тесты не сломаны;
* 3 skipped — известный baseline `tests/test_migrations.py`: цикл
  upgrade/downgrade/upgrade требует отдельной БД `TEST_MIGRATION_DATABASE_URL`
  (переменная не задана; в CI запускается через `scripts/check_migrations.sh`).

Гигиена БД после прогонов:

| Проверка | Значение |
|---|---|
| `karier_test_db`, alembic revision | `0019_ui_modules` |
| `gis.sites` | 1 площадка `zapadny1`, `is_active=true`, `ui_modules={}` |
| `audit.audit_log`, `action='ui.config_updated'` | 22 строки (append-only; каждый прогон модуля добавляет 2 записи — по одной в тестах 2 и 5; журнал тестами не удаляется) |
| рабочая `karier_db` | revision `0018_universal_core`, колонки `gis.sites.ui_modules` **нет** — не тронута |

## 4. Наблюдения по контракту (для приёмки)

* `PUT` сохраняет **полный resolved-снимок** всех 9 модулей, а не присланный diff —
  в БД видно ровно то, что отдаёт API; новые модули каталога в будущем получат
  `default_enabled=true` при резолве.
* Идемпотентность реализована на уровне «итог не изменился»: повторный `PUT`
  возвращает `changed=false`, `changed_modules={}` и **не** пишет аудит.
* Валидация атомарна: неизвестный id в запросе отменяет применение валидных
  флагов из того же тела.
* Ошибки в формате problem+json: `ui.unknown_module` (доменная, с `fields`) и
  `validation.failed` (pydantic, русский текст «ожидается да/нет»).
* `site_id` опционален; без него — активная площадка; несуществующий `site_id` → 404.
* Дефолт `{}` = все включены: обратная совместимость подтверждена и в API, и в БД.

## 5. Хеши (SHA-256)

Протестированный код (фиксирует, что именно проверялось):

| Файл | SHA-256 |
|---|---|
| `backend-v2/app/api/routers/ui_config.py` | `81b5bff81f34b7bfa6d67c2427b48d85eda2d8c980bcbe5838341e3fd5e91723` |
| `backend-v2/app/services/ui_config.py` | `20218c52188ef313d9a1163c28e198d1f9526be950854c4a1ed278e7ca16fe7b` |
| `backend-v2/app/schemas/ui_config.py` | `34114663fdcb5b29f5e098f3160bd66d5c4bc1ef3354e852a8bf9b3292c6e845` |
| `backend-v2/alembic/versions/0019_ui_modules.py` | `d7aa2851ffbb7f7a82434ff91a36e39aa11f122e7f7557b94c96c690d50bcbc7` |

Результат QA (единственный изменённый файл):

| Файл | Размер | Строк | SHA-256 |
|---|---|---|---|
| `backend-v2/tests/test_ui_config.py` | 23 657 Б | 598 | `415e86355624d84c0b2c2d12510c947ea4abcdea117b61a7132755fc57a6422d` |

## 6. Как воспроизвести

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q tests/test_ui_config.py
.\venv\Scripts\python.exe -m pytest -q
```

Требования: DSN `karier_test_db` в `backend-v2/tests/.env.test` (или
`TEST_DATABASE_URL`) и засеянная БД (`seed.py`) — иначе `conftest.py` падает
fail-fast с понятным сообщением.

---

**Вывод:** API модульной конфигурации интерфейса закреплён тестами по всем
пунктам приёмки этапа 5; полный регресс зелёный (255 passed / 0 failed), тестовая
БД возвращена в исходное состояние, рабочая `karier_db` не тронута.
