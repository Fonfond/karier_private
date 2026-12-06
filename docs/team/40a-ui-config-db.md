# Этап 5 «Динамический UI»: БД и API конфигурации модулей (db_agent)

Дата: 06.12.2026 · миграция `0019_ui_modules` · проверено на `karier_test_db`
Рабочая БД `karier_db` **не менялась**: после всех прогонов она остаётся на ревизии
`0018_universal_core`, колонки `gis.sites.ui_modules` там нет (проверка — §7).

## 1. Итог

| Требование контракта t1 | Статус | Чем подтверждено |
|---|---|---|
| Миграция 0019 additive: `gis.sites.ui_modules` JSONB NOT NULL DEFAULT `'{}'`, up→down→up на `karier_test_db`, данные не теряются, рабочая `karier_db` не тронута | ✅ | §3, §6: цикл `0018 → 0019 → 0018 → 0019`; до/после 1 площадка / 5055 объектов / 3788 связей / 12967 портов; `karier_db` — ревизия 0018, колонки нет (§7) |
| Каталог: `lighting_masts, lines, cables, schema, inspections, defects` + вкладки карточки `documents, photos, history`; лейблы/группы; все по умолчанию включены; неизвестный id → 422 | ✅ | §4, §5.2, §6: 9 модулей, 2 группы, `default_enabled=true` у всех; `PUT {"not_a_module":false}` → 422 `ui.unknown_module` |
| `GET /api/ui/config` (любой авторизованный) — полная конфигурация с дефолтами (`{}` → все `true`), стабильная форма и версия; старый интерфейс работает без изменений | ✅ | §5.1, §6: 401 без токена, 200 для admin/operator/viewer; форма из 7 ключей, `version=1`, `catalog_version`; `SiteOut` и старые эндпоинты не менялись |
| `PUT /api/ui/config` (только admin) — сохраняет булевы флаги, валидирует id/типы, пишет `audit.audit_log` (`ui.config_updated` с актором и diff), идемпотентен; не-admin → 403 | ✅ | §5.2, §6: 200/`changed=true` + diff; повторный PUT → `changed=false` без новой записи аудита; operator/viewer → 403, конфиг не меняется; аудит: `actor_tab_no=000001`, `actor_role=admin`, payload `changed/before/after` |
| Прямая проверка на свежей/пустой БД и на существующей: дефолт всё включено, после PUT→GET изменения сохраняются; старые эндпоинты/тесты не сломаны; отчёт с контрактом и хешами | ✅ | §5.3, §6, §8: пустая БД (нет площадок) → `site=null`, все `true`; полный pytest **249 passed, 3 skipped**; `alembic check` без новых расхождений; §9 — хеши |

## 2. Хранилище: почему per-site JSONB `gis.sites.ui_modules`

Рассматривались два варианта из постановки: отдельная таблица `system_ui_modules`
(глобальные строки-модули) и JSONB-колонка на площадке. Выбран **per-site JSONB**:

* **Каталог — это код, а не данные.** Подписи, группы, порядок и значения по
  умолчанию заданы в `app/services/ui_config.py` и меняются вместе с релизом.
  Отдельная таблица потребовала бы data-миграций при каждом изменении каталога
  и допускала бы расхождение «строки в БД ≠ каталог в коде».
* **Состояние — 9 булевых флагов.** JSONB-колонка даёт атомарную запись снимка
  конфигурации одной строкой `UPDATE`, без JOIN и без таблицы на каждый чих.
* **Мультиплощадочность этапа 4.** `gis.sites` уже существует (0018), поэтому
  конфигурация логично живёт на площадке; глобальная таблица потребовала бы
  суррогатный `site_id`/отдельный scope и перенос данных при появлении второй
  площадки.
* **Обратная совместимость.** `NOT NULL DEFAULT '{}'` — все существующие
  площадки сразу получают пустой объект, который резолвится в «всё включено»;
  старый UI даже не обязан вызывать новый эндпоинт.

Семантика хранения:

* `{}` (значение по умолчанию, в т.ч. у всех старых строк) — **все модули
  включены**.
* PUT сохраняет **полный resolved-снимок** (все 9 id → bool). Это буквально
  «сохраняет булевы флаги» и делает содержимое БД равным ответу GET.
* Модуль, добавленный в каталог **позже**, в сохранённом снимке отсутствует и
  получает `default_enabled=true` при резолве — новые модули не «выключаются»
  задним числом.
* Неизвестные/повреждённые значения (`null`, строка) при чтении игнорируются и
  заменяются дефолтом: JSONB — не типизированный флаг, интерфейс не должен
  падать из-за ручной правки.

## 3. Миграция `0019_ui_modules`

Файл: `backend-v2/alembic/versions/0019_ui_modules.py`,
`down_revision = 0018_universal_core`. Только additive:

```sql
ALTER TABLE gis.sites
      ADD COLUMN ui_modules jsonb NOT NULL DEFAULT '{}'::jsonb;
COMMENT ON COLUMN gis.sites.ui_modules IS 'Модули интерфейса (этап 5): {} = все включены';
UPDATE gis.sites SET ui_modules = '{}'::jsonb WHERE ui_modules IS NULL;  -- явный backfill
```

* Модель: `app/models/gis.py::Site.ui_modules` (`JSONB`, `nullable=False`,
  `server_default="'{}'::jsonb"`, тот же комментарий), поэтому
  `compare_metadata`/`alembic check` не видят новых расхождений (§6.4).
* `UPDATE ... WHERE ui_modules IS NULL` после `ADD COLUMN` — no-op по факту
  (`NOT NULL DEFAULT` заполняет все строки), но делает состояние явным и
  проверяемым; выполняется в той же транзакции.
* Откат: `DROP COLUMN gis.sites.ui_modules`. Удаляется только новая колонка;
  площадки, объекты, схема, аудит не затрагиваются. Содержимое самой колонки
  при откате теряется вместе с ней — это ожидаемая семантика additive-колонки
  (бизнес-данные этапа 5 в ней не хранятся: это настройки интерфейса, а их
  источник правды на время отката — прежний UI «всё включено»).

## 4. Каталог модулей

`app/services/ui_config.py::UI_MODULES` (порядок = порядок переключателей):

| id | label | group | kind | default_enabled |
|---|---|---|---|---|
| `lighting_masts` | Мачты освещения | `modules` | module | true |
| `lines` | Линии | `modules` | module | true |
| `cables` | Кабели | `modules` | module | true |
| `schema` | Однолинейная схема | `modules` | module | true |
| `inspections` | Обходы и осмотры | `modules` | module | true |
| `defects` | Дефекты | `modules` | module | true |
| `documents` | Документы | `asset_tabs` | card_tab | true |
| `photos` | Фотографии | `asset_tabs` | card_tab | true |
| `history` | История | `asset_tabs` | card_tab | true |

Группы: `modules` — «Модули интерфейса», `asset_tabs` — «Вкладки карточки
объекта». У каждого модуля есть `description` (что скрывается) и `sort_order`.
`CATALOG_VERSION = "2026-12-06.1"`.

## 5. API-контракт `/api/ui/config`

Роутер: `app/api/routers/ui_config.py`, схемы: `app/schemas/ui_config.py`,
сервис: `app/services/ui_config.py`. Оба метода принимают необязательный
`?site_id=<uuid>` (по умолчанию — активная площадка, как `GIS.get_site`).

### 5.1. GET `/api/ui/config` — любой авторизованный

```json
{
  "version": 1,
  "catalog_version": "2026-12-06.1",
  "site": {"id": "…", "code": "zapadny1", "name": "…"},
  "modules": {"lighting_masts": true, "lines": true, "cables": true,
               "schema": true, "inspections": true, "defects": true,
               "documents": true, "photos": true, "history": true},
  "items": [
    {"id": "lighting_masts", "label": "Мачты освещения", "group": "modules",
     "kind": "module", "description": "…", "default_enabled": true,
     "enabled": true, "sort_order": 10}
  ],
  "groups": [
    {"code": "modules", "label": "Модули интерфейса",
     "items": ["lighting_masts", "lines", "cables", "schema", "inspections", "defects"]},
    {"code": "asset_tabs", "label": "Вкладки карточки объекта",
     "items": ["documents", "photos", "history"]}
  ],
  "has_overrides": false
}
```

Стабильная форма: ровно ключи `version, catalog_version, site, modules, items,
groups, has_overrides`. `modules` — карта для feature-flags клиента,
`items`/`groups` — готовый каталог для админ-вкладки. Без токена — 401.
На пустой БД (нет ни одной площадки) — 200, `site=null`, `modules` все `true`
(проверено, §6.3). Неизвестный `site_id` — 404.

### 5.2. PUT `/api/ui/config` — только admin

Запрос — **частичное** обновление (передаются только изменяемые модули,
остальные сохраняют текущее значение):

```json
{"modules": {"lighting_masts": false, "cables": false}}
```

`modules` — `dict[str, StrictBool]`: строка `"false"`/`1`/`0` → 422 (не
«включено»), неизвестный id → 422 `ui.unknown_module` с `fields`
(`modules.<id>`). Пустое тело/без `modules` → 422.

Ответ — та же форма, что GET, плюс результат сохранения:

```json
{
  "version": 1, "catalog_version": "…", "site": {…},
  "modules": {"lighting_masts": false, "cables": false, "lines": true, "…": true},
  "items": […], "groups": […], "has_overrides": true,
  "changed": true,
  "changed_modules": {
    "lighting_masts": {"from": true, "to": false},
    "cables": {"from": true, "to": false}
  }
}
```

* **Права:** не-admin (operator/viewer) → 403 `perm.denied`; в журнал пишется
  `perm.denied`, конфигурация не меняется.
* **Валидация:** известные id каталога + строго булевы значения (Pydantic
  `StrictBool`); иначе 422 в формате problem+json с `fields`.
* **Аудит:** при реальном изменении — `audit.audit_log.action='ui.config_updated'`,
  `entity='ui_config'`, `entity_id=<site_id>`, актор из контекста запроса
  (`actor_id`, `actor_tab_no`, `actor_role`) + payload
  `{site_id, site_code, changed:{id:{from,to}}, before:{…}, after:{…}}`;
  `detail` — «Изменены модули интерфейса: …».
* **Идемпотентность:** повторный PUT с теми же значениями → 200,
  `changed=false`, `ui_modules` не перезаписывается, новая запись аудита **не**
  создаётся (проверено: число строк `ui.config_updated` не растёт).
* PUT на пустой БД без площадки → 409 `ui.site_required` (хранить негде);
  после `seed_gis.py` работает как обычно.

### 5.3. Обратная совместимость

* `SiteOut` (`GET /api/site`, `/api/sites`) **не расширялся** — форма прежняя.
* Старые эндпоинты (`/api/assets`, `/api/site`, `/api/schema/blocks`,
  `/api/container-templates`, `/api/topology/graph`, …) отвечают 200 (§6.2).
* Без вызова PUT колонка остаётся `{}` → все модули включены → старый UI
  выглядит и работает как раньше; новый клиент может вообще не знать про
  конфигурацию, пока админ ничего не выключил.

## 6. Проверки

### 6.1. Цикл миграции на `karier_test_db` (рабочая БД не тронута)

`alembic` берёт DSN из `backend-v2/.env` (`karier_db`), поэтому база
подменяется переменной окружения — иначе миграция ушла бы в рабочую БД:

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_test_db"
.\venv\Scripts\python.exe -m alembic upgrade head      # 0018 -> 0019
.\venv\Scripts\python.exe -m alembic downgrade -1      # 0019 -> 0018
.\venv\Scripts\python.exe -m alembic upgrade head      # 0018 -> 0019 (повторно)
```

| Что | До (0018) | После upgrade (0019) | После downgrade −1 | После повторного upgrade |
|---|---|---|---|---|
| Ревизия | `0018_universal_core` | `0019_ui_modules` | `0018_universal_core` | `0019_ui_modules` |
| `gis.sites.ui_modules` | — | `jsonb NOT NULL DEFAULT '{}'::jsonb` | нет | есть, `{}` у всех площадок |
| `gis.sites` / `assets` / `links` / `asset_ports` | 1 / 5055 / 3788 / 12967 | те же | те же | те же |
| `ui_modules` значение площадки | — | `{}` | — | `{}` |

Все три шага — exit 0. Комментарий колонки присутствует
(`col_description('gis.sites'::regclass, …)` не NULL).

### 6.2. Ручная проверка API (TestClient, `karier_test_db`)

Скрипт `C:\karier\.tmp\stage5_check.py` (вне репозитория): **51 проверка — все PASS**,
после прогона конфигурация возвращена в `{}`, временные сотрудники/площадка
удалены. Покрыто:

| Проверка | Результат |
|---|---|
| admin login; `GET /api/ui/config` без конфига | 200; `version=1`; 9 модулей в порядке каталога; все `true`; `has_overrides=false`; ровно 7 ключей |
| `GET` без токена | 401 |
| `PUT` operator / viewer | 403 / 403; `ui_modules` в БД не изменился |
| `PUT` admin `{lighting_masts:false, cables:false}` | 200, `changed=true`, diff `{from:true,to:false}`; в БД полный снимок; аудит `+1`, `actor_tab_no=000001`, `actor_role=admin`, payload diff+before+after |
| `GET` после PUT | 200, `lighting_masts=false`, `cables=false`, `has_overrides=true` |
| повторный тот же PUT | 200 `changed=false`; аудит не вырос; флаги те же |
| `PUT {lighting_masts:true}` (включение обратно) | 200, `changed=true`, GET/БД `true` |
| `PUT {"not_a_module":false}` | 422 `ui.unknown_module` (+`fields.modules.not_a_module`) |
| `PUT {cables:"false"}` / `{cables:0}` / `{}` | 422 / 422 / 422 |
| per-site: временная площадка + `?site_id=` | 200, флаг сохраняется в её `ui_modules`; активная площадка не меняется |
| «пустая БД»: все площадки `is_active=false` | 200, `site=null`, все `true`, `has_overrides=false` (ветка «нет площадки»); флаг восстановлен |
| `GET ?site_id=<неизвестный>` | 404 |
| старые эндпоинты `/api/site`, `/api/assets?limit=1`, `/api/schema/blocks`, `/api/container-templates?kind=equipment`, `/api/topology/graph` | все 200 |

### 6.3. Pytest

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q tests/test_universal_core.py
```

| Прогон | Результат |
|---|---|
| Контрактный файл `tests/test_universal_core.py` | **15 passed** (17.47 s) |
| Смежные наборы (`test_gis_api`, `test_final_api`, `test_admin_api`, `test_api_contract_validation`, `test_ux_api`) | **35 passed** (36.49 s) |
| Повторно после финальной правки аудита: `test_universal_core` + `test_admin_api` | **26 passed** (26.37 s) |
| **Полный прогон `pytest -q`** | **249 passed, 3 skipped** (391.09 s) — ровно целевые «249+» этапа |

`3 skipped` — это три интеграционных теста `tests/test_migrations.py` (цикл
`downgrade base` требует отдельной `TEST_MIGRATION_DATABASE_URL` и по умолчанию
пропускается); новых skip/fail относительно baseline нет.

### 6.4. Autogenerate / модель

`alembic check` на head 0019 показывает только известный baseline-дрейф S-10
(те же 29 операций: 4 индекса, 2 FK, 23 комментария таблиц). Операций
`add_column`/`remove_column` по `ui_modules` **нет** — модель и миграция
согласованы, `ui_modules` в списке расхождений не появляется.

## 7. Рабочая БД `karier_db` (не тронута)

Чтение (только SELECT, без записи):

```
db= karier_db
rev= 0018_universal_core
gis.pits  = VIEW, gis.sites = BASE TABLE (как после 0018)
ui_modules column: 0
sites: 1
```

Новый код при запуске на рабочей БД потребует `alembic upgrade head`
(штатно — Docker `entrypoint.sh`: ждёт БД, делает `alembic upgrade head`,
запускает uvicorn). Отдельно на `karier_db` миграция в этой задаче **не
накатывалась** — запрет контракта.

## 8. Проверка «свежая/пустая БД»

* Схема на пустой БД: `ADD COLUMN ... NOT NULL DEFAULT '{}'` не требует
  backfill-строк — таблица может быть пустой, колонка создаётся сразу.
* API на БД без площадок: `GET /api/ui/config` → 200, `site=null`, все модули
  `true` (ветка `Site | None` в `config_payload`); PUT в этом состоянии → 409
  `ui.site_required` с понятным текстом (сохранять per-site некуда). Проверено
  вручную через временное отключение площадки (§6.2) и напрямую
  `config_payload(None)`.
* На существующей БД: до/после PUT значения сохраняются и читаются (§6.2).

## 9. Изменённые файлы и хеши (SHA-256, от `C:\karier\karier`)

| Файл | Размер | SHA-256 |
|---|---|---|
| `backend-v2/alembic/versions/0019_ui_modules.py` | 3157 | `d7aa2851ffbb7f7a82434ff91a36e39aa11f122e7f7557b94c96c690d50bcbc7` |
| `backend-v2/app/models/gis.py` | 23054 | `e04ddf9ca4fca215c2763fe84279444d7e0f5527791e69361c92ab19ddc8aca5` |
| `backend-v2/app/services/ui_config.py` | 12733 | `20218c52188ef313d9a1163c28e198d1f9526be950854c4a1ed278e7ca16fe7b` |
| `backend-v2/app/schemas/ui_config.py` | 2496 | `34114663fdcb5b29f5e098f3160bd66d5c4bc1ef3354e852a8bf9b3292c6e845` |
| `backend-v2/app/api/routers/ui_config.py` | 2590 | `81b5bff81f34b7bfa6d67c2427b48d85eda2d8c980bcbe5838341e3fd5e91723` |
| `backend-v2/app/api/routers/__init__.py` | 568 | `a493151720a3064ef68e314459e9bc7da106ce491a4efb4cf0bbb0868c936b53` |
| `backend-v2/app/main.py` | 9179 | `7c64a6da05f554144127fe7c363315bb419437139abe9b7ddf22b9740020037f` |
| `docs/team/40a-ui-config-db.md` | — | — (этот файл) |

`karier/src-v2` и `backend-v2/tests` по условию задачи не менялись.

## 10. Замечания и границы

* **Контракт для `ui_agent`** (t2): GET отдаёт `modules` — карту
  `{module_id: enabled}`; для админки — `items`/`groups` с подписями; PUT шлёт
  `{"modules": {"<id>": false}}` (частично, только изменяемые), ответ содержит
  `changed`/`changed_modules`. Форма ответа стабильна (`version=1`).
* **Тесты не менялись.** `tests/conftest.py` не чистит `gis.sites`, поэтому
  тестам этапа 5 (t3) нужно самим возвращать `ui_modules` в `{}` после
  проверок PUT, иначе изменённый флаг утечёт в следующие прогоны. Уборка
  `ui.config_updated` из `audit.audit_log` невозможна (журнал append-only по
  триггеру) — тесты должны учитывать накопленные строки.
* **Идемпотентность** — по итоговому состоянию: повторный PUT с теми же
  значениями не пишет ни `ui_modules`, ни аудит. PUT с другим набором пишет
  новый снимок и новую запись.
* **Откат 0019** удаляет только новую колонку (настройки интерфейса);
  бизнес-данные не затрагиваются. Если понадобится сохранять настройки между
  downgrade/upgrade — это отдельная задача с backup-таблицей.
* **Сиды** (`seed_gis.py`) не менялись: `ui_modules` получает `{}` по
  `server_default`, то есть «всё включено» — совместимо с demo-данными и Docker.
* Docker-сборка в этой задаче не запускалась (stage-level проверка t4);
  миграция совместима с `entrypoint.sh`, новых зависимостей нет.
