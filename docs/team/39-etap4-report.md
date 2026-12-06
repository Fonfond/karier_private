# Этап 4 — универсализация ядра: итог и приёмка

Дата: 06.12.2026 · команда `karier-universal-core` · вердикт t4: **PASS** (с оговорками)

## 1. Результаты по агентам

| Задача | Агент | Итог |
|---|---|---|
**t1** | db_agent | миграция **0018_universal_core**: `pits`→`sites` + VIEW `gis.pits`, `site_type`, `links.link_kind` (backfill 301 cable / 3487 other), `container_templates` (20: 17 blocks + БКРУ-6 + ПС 2×17 + КТП), CRUD + атомарный instantiate; универсальные атрибуты (тип без voltage = 201) |
**t2** | ui_agent | площадка из `GET /api/site` (Площадка/Завод/Цех/Подстанция), «Карьер» в `src` = 0; «Типы» → «Шаблоны контейнеров» (CRUD, предпросмотр) + «Цвета связей» (`link_kind`) + «Площадка»; шаблон сразу в «Библиотеке блоков» |
**t3** | qa_agent | `test_universal_core.py` — 15 тестов: гребёнка 1+6 → 6, БКРУ-6, ПС 34, валидация 422/403, sites-совместимость, link_kind, тип без voltage; baseline `test_migrations.py` обновлён под sites |
**t4** | qa_agent | приёмка: миграции up/down/up, полный регресс, **Docker build/up/healthy**, сквозной смоук (гребёнка 6, БКРУ 6, площадка «Западный №1», цвета pipe/signal), 11 скриншотов |

## 2. Проверки

| Проверка | Результат |
|---|---|
Миграция 0018 | up→down→up rc0; данные 5055/12967/3788; `gis.pits` VIEW, `gis.sites` TABLE, `site_type`, `link_kind` на месте |
Полный pytest | **249 passed, 3 skipped, 0 failed** (435,61 с) |
Фронтенд | typecheck 0, build 0 (523 модуля), **vitest 140** |
Docker | `compose build` rc0, `up -d` rc0; api/db/web **healthy**; сайт 200; `/api/health/ready` ok; login 200; entrypoint применил 0017→0018 |
Сквозной смоук | UI-шаблон «Гребёнка · 1+6» → parent + 6 детей; старый `/api/schema/composite` БКРУ → 6 ячеек; площадка «Западный №1», «Карьер» в UI нет; pipe/signal 201, цвета `rgb(34,197,94)` / `rgb(245,165,36)`, легенда «Связи по среде» |
Хеши источников | app 83 ф. `34a48fc0…`, tests 37 ф. `56c0d3ed…`, src-v2 121 ф. `d93d6458…` — до/после совпали |

## 3. Раскатка на рабочую БД

- бэкап: `C:\karier\.local\backups\karier_db-before-0018-20261206-202919.dump` (0,89 МБ);
- `alembic upgrade head` → **0018**, `sites=1`, `container_templates=31`, `link_kind` есть;
- dev-стек перезапущен: API 8001 + Vite 5174, сайт 200, `/api/site` → «Западный №1», тип `quarry`;
- Docker-стенд (8080) уже на новой сборке: healthy, сайт 200, `/api/site` и `/api/container-templates` отвечают.

## 4. Оговорки приёмки (документированы, не блокируют)

1. Кастомный `container_template`, созданный админом, не переживает `downgrade 0018` (таблица пересоздаётся из `schema_blocks`: 21→20); базовые данные целы.
2. Представление `gis.pits` создано до `ADD COLUMN site_type` и не отдаёт `site_type` (чтение старых полей работает).
3. В данных карты осталось «Локальная СК карьера, м» — текст CRS, не имя площадки.
4. Демо-том compose содержит артефакты приёмки (Гребёнка), можно очистить `docker compose down -v` при необходимости.
5. Docker Desktop на машине поднимался вручную.

## 5. Итог

Система больше не привязана к «карьеру» и электрике на уровне ядра: площадки (`sites` + `site_type`), универсальные контейнерные шаблоны (`container_templates`, конструктор в UI), среда связей (`link_kind` + настраиваемые цвета), атрибуты через `asset_type_fields`. Электрика (БКРУ-6, ПС 17/секция, напряжения) продолжает работать как один из профилей — регресс подтверждён.

## 6. Артефакты

`docs/team/39a-universal-db.md`, `39b-universal-ui.md` (+17 скриншотов), `39c-universal-tests.md`, `39d-universal-acceptance.md` (+11 скриншотов); тесты `backend-v2/tests/test_universal_core.py`; UI: `ContainerTemplatesTab`, `LinkColors`, `SiteSettings` (по отчёту 39b).

## 7. CI: найденный и исправленный регресс сидинга (после приёмки)

Первый прогон CI на коммите `8c13ce0` уронил Backend на двух тестах:
`GET /api/container-templates/bkru|substation` → **404**. Причина: на чистой БД миграция 0018 создаёт встроенные шаблоны только для уже существующих `asset_types`, а в CI порядок «миграции → сиды»; `seed_schema_blocks.py` таблицу `container_templates` не заполнял. Локально не воспроизводилось — в тестовой БД типы/шаблоны остались с прошлых прогонов.

Исправление (`3043664`, без 0019 и без правки 0018):
* идемпотентная `seed_builtin_equipment_templates()` — создаёт только незанятые коды `bkru`=6, `substation`=2×17, `ktp`=0+разъединитель; правки админа/переименования не перезаписывает;
* вызывается из `seed_schema_blocks.py` и `seed_equipment_model.py`;
* проверено на чистой scratch-БД: 20 шаблонов (17 блоков + 3 состава), API 200, instantiate 6/34/1; повторный сид — 0 дублей; `test_universal_core` + `test_stage2_equipment` — 28 passed; полный pytest — **249 passed, 3 skipped**.

CI run **[47651658795](https://github.com/Fonfond/karier_private/actions/runs/47651658795)** на `3043664`: **Backend ✅ · Frontend ✅ · Migrations ✅**.

Отчёты фикса: `39e-template-seed-fix.md`, `39f-template-seed-acceptance.md`.