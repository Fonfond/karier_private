# 39e. Идемпотентный сидинг `gis.container_templates` для чистой БД

Дата: 06.12.2026 · статус: **готово к приёмке** · исполнитель: db_agent
Область: `backend-v2/app/`, `backend-v2/seed_schema_blocks.py`, `backend-v2/seed_equipment_model.py`
(правка `alembic/versions/0018_universal_core.py` **не выполнялась**, новая миграция 0019 **не создавалась**).

## 1. Проблема (CI-регресс)

На чистой БД порядок CI такой: `alembic upgrade head` → `seed.py` → `seed_gis.py` →
`seed_topology.py` → `seed_schema_blocks.py`. Миграция `0018_universal_core` вставляет
встроенные составы БКРУ/ПС/КТП через `INSERT ... SELECT` по `gis.asset_types`, но на
момент upgrade типов ещё нет — вставка даёт 0 строк. `seed_schema_blocks.py` писал
только историческую `gis.schema_blocks` и не трогал новую `gis.container_templates`.
Итог на свежей БД: `/api/container-templates` пуст, `GET /api/container-templates/bkru`
→ 404, тесты БКРУ/ПС падают.

## 2. Что сделано

### 2.1 `app/services/container_templates.py`

Добавлена идемпотентная функция `seed_builtin_equipment_templates(db)`:

* обходит активные `gis.asset_types` и по `equipment_templates.profile_for_type()`
  определяет БКРУ/ПС/КТП (`bkru*`, `ktp*`, `ps_35*`/`substation`, «бкру/ктп/подстанц»
  в названии);
* для каждого профиля, **если код шаблона ещё не занят**, создаёт
  `gis.container_templates` (`kind='equipment'`, `block_type='composite'`, `sort=50`,
  `parent_type_id` = тип, `code` = код типа) с каноническим `template_json` из
  `equipment_templates.builtin_template()`:
  * `bkru` — ровно 6 ячеек (`in,out,out,sectional` + `out,in`), meta `cells=6`;
  * `substation` — 2 секции по 17 (`1 in + 15 out + 1 sectional`), meta
    `cells_per_section=17`;
  * `ktp` — 0 ячеек + вводной разъединитель (`razedinitel`, 6 кВ);
* существующая запись с тем же кодом **не перезаписывается и не оживляется** —
  правки админа (имя/состав/архив) сохраняются;
* возвращает `{templates_created, templates_existing, templates_created_codes}`.

Библиотека блоков синхронизируется уже существующей `schema_blocks.sync_legacy_blocks()`
(копирует `gis.schema_blocks` → `container_templates` по `code`, не перезаписывая
существующие коды).

### 2.2 `seed_schema_blocks.py` (выполняется в CI)

* после upsert'ов библиотеки вызывает `sync_legacy_blocks(db)` и
  `seed_builtin_equipment_templates(db)`, печатает результат:
  `Библиотека блоков готова: 17 шаблонов` /
  `Контейнерные шаблоны: перенесено блоков 17, встроенных составов создано 3
  (substation,bkru,ktp), уже было 0, всего 20`;
* библиотека расширена до **17 шаблонов** (7 composite + 10 simple): добавлены
  демо-символы `ekg`, `pktp`, `pktp_04`, `yakno`, которые раньше приходили только
  с демо-дампом (`backups/`, в CI отсутствует), поэтому на чистой БД теперь тот же
  набор, что в эталонной демо-базе;
* guard: если `gis.container_templates` ещё нет (БД на ревизии ≤0017), сид
  не падает и печатает подсказку выполнить `alembic upgrade head` — прежние сиды
  остаются совместимыми.

### 2.3 `app/seed_equipment_model.py`

В `apply()` добавлены те же два шага (sync legacy-блоков + встроенные составы) под
guard-ом наличия таблицы; в вывод добавлены строки «блоков в container» и
«составов в container». Нужно для локального сценария «миграции → демо-дамп → добор
модели»: миграция 0018 там тоже могла пройти до появления типов.

## 3. Проверка на чистой scratch-БД

Создана отдельная БД `karier_t5_scratch` (owner `karier_user`, UTF8, template0),
после проверки удалена. `DATABASE_URL` явно указывал на неё; `karier_test_db` и
`karier_db` этими командами не менялись.

```powershell
$env:DATABASE_URL = "postgresql+psycopg://karier_user:<пароль>@127.0.0.1:5432/karier_t5_scratch"
python -m alembic upgrade head
python seed.py; python seed_gis.py; python seed_topology.py; python seed_schema_blocks.py
```

### 3.1 Результат первого сида (чистая БД)

| Проверка | Результат |
|---|---|
| `gis.schema_blocks` | 17 |
| `gis.container_templates` всего | **20** |
| — `kind='schema_block'` | **17** (`substation_35_6`, `bkru_standard`, `ktp_standard`, `yakno6`, `pktp_standard`, `pktp_63`, `pktp_630`, `ekg`, `load_04`, `pktp`, `pktp_04`, `pole`, `recloser`, `rlnd`, `source_35`, `yakno`, `yakno1`) |
| — `kind='equipment'` | **3**: `bkru`, `substation`, `ktp` |
| `bkru` | `children_count=6`, meta `cells=6` |
| `substation` | `children_count=34`, meta `cells_per_section=17`, `section_count=2` |
| `ktp` | `children_count=0`, `has_disconnector=true` |

### 3.2 API на свежей БД (TestClient, DATABASE_URL=scratch)

| Проверка | Результат |
|---|---|
| `GET /api/container-templates` | 200; в списке `bkru`, `substation`, `ktp` (+17 блоков) |
| `GET /api/container-templates/bkru` | 200, `kind=equipment`, `children_count=6` |
| `POST /api/container-templates/bkru/instantiate` | 201, `children=6` |
| `POST /api/container-templates/substation/instantiate` | 201, `children=34` |
| `POST /api/container-templates/ktp/instantiate` | 201, `children=1`, `disconnector_id` заполнен |

### 3.3 Идемпотентность и сохранность правок админа

* Повторный `seed_schema_blocks.py`: `перенесено блоков 0, составов создано 0,
  уже было 3, всего 20` — count не растёт, `count(*)=count(distinct code)` = true.
* Создан кастомный шаблон `qa5-admin-<sfx>` через API и переименован встроенный
  `bkru` («Admin BKRU …»). После повторного сида: кастомный шаблон на месте,
  имя `bkru` не перезаписано, всего 21 = 20 встроенных + 1 кастомный.
* Повторный `python -m app.seed_equipment_model`: `составов создано 0, уже было 3`.

### 3.4 Совместимость с ревизией 0017 и полным CI-порядком

* На scratch выполнены `alembic downgrade -1` (0018→0017), затем
  `seed_schema_blocks.py`: сид отработал, вывел
  `! gis.container_templates нет — выполните alembic upgrade head…` и не упал;
  `seed_equipment_model` тоже отработал с нулевыми счётчиками. После
  `upgrade head` повторный сид снова дал 20 шаблонов.
* Полный CI-порядок сидов на scratch: `seed.py → seed_gis.py → seed_topology.py →
  seed_schema_blocks.py → seed_demo_sketch.py → seed_demo.py → seed_break_glass.py` —
  все exit 0; `seed_demo_sketch` ставит блоки через `blocks_service.get_block`, т.е.
  уже через `container_templates`.

## 4. Регресс pytest

```powershell
cd C:\karier\karier\backend-v2
.\venv\Scripts\python.exe -m pytest -q tests/test_universal_core.py tests/test_stage2_equipment.py
```

**28 passed, 580 warnings in 38.93 s** (exit 0) — тесты БКРУ-6/ПС-17/КТП и весь
этап 2 зелёные. `tests/test_universal_core.py` написан qa_agent (t3) и в этой
задаче не менялся.

## 5. Изменённые файлы и хеши (SHA-256, от `C:\karier\karier`)

| Файл | Размер | SHA-256 |
|---|---|---|
| `backend-v2/app/services/container_templates.py` | 27166 | `0db07824bf02e4b393cf0e562dca155ca2e18e29c5b337d7ca394747b6212283` |
| `backend-v2/app/seed_equipment_model.py` | 5049 | `219e02a34620a4f961cc28568dd6c5c348d5a3c0e6bc206860ad785d71b612ec` |
| `backend-v2/seed_schema_blocks.py` | 21245 | `60e10f39e761056b94d483e637e0ba506ba161f48eb5f2b8f12e735fde6b7fe3` |
| `docs/team/39e-template-seed-fix.md` | — | — (этот файл) |

`alembic/versions/0018_universal_core.py`, `tests/`, `src-v2/`, `Dockerfile`,
`requirements.txt` не менялись; новых миграций нет.

## 6. Замечания и границы

* Причина была именно в порядке «миграция раньше типов» + отсутствии синка в
  `seed_schema_blocks.py`; чинится без изменения уже применённой 0018 и без 0019.
* `seed_builtin_equipment_templates` уважает существующие коды: удалённый/архивный
  админом встроенный шаблон повторным сидом **не оживляется** (это осознанно:
  правки админа важнее автоматического восстановления). Если понадобится
  «восстановить удалённое» — отдельная админ-операция.
* Набор библиотеки на чистой БД теперь 17 шаблонов (совпадает с демо-базой);
  на существующих БД с 13 блоками сид только добавит недостающие 4 (`ekg`, `pktp`,
  `pktp_04`, `yakno`), существующие не тронет.
* Проверка выполнена на отдельной scratch-БД и на `karier_test_db`; рабочая
  `karier_db` в рамках t5 не изменялась (все команды шли с явным `DATABASE_URL`).
  На момент финальной проверки она уже была на 0018 — миграцию накатил другой
  процесс команды, не t5.
