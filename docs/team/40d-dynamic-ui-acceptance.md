# 40d — Приёмка этапа 5 «Динамический UI» (qa_agent)

**Задача:** t4 — независимая приёмка модульной конфигурации интерфейса.
**Дата:** 06.12.2026.
**Исполнитель:** qa_agent (attempt `ddc72450-5751-492c-9f25-68c356252709`).
**Проверяемые артефакты:** t1 (`40a-ui-config-db.md`), t2 (`40b-dynamic-ui.md`), t3 (`40c-ui-config-tests.md`).
**Ограничение:** ничего не исправлялось; изменён только этот отчёт и каталог скриншотов `docs/team/40d-shots/`.

## ВЕРДИКТ: **ПРИНЯТО (PASS)**

Все 6 критериев приёмки выполнены. Полный регресс зелёный (pytest 255 passed / 0 failed,
tsc/build/vitest зелёные, Docker healthy), браузерный смоук — **40/40 PASS**, 0 исключений,
0 `console.error`; рабочая `karier_db` не тронута. Есть три оговорки, не влияющие на
приёмку (см. §9): у `lighting_masts` нет собственного маршрута/пункта меню, браузерные
проверки выполнены на тестовом стенде (vite 5175 → API 8002 → `karier_test_db`), а
миграционный цикл выполнялся с явным `DATABASE_URL` на тестовую БД.

---

## 1. Среда и методика

* **Тестовая БД:** PostgreSQL, `karier_test_db` (1 площадка `zapadny1`, 5055 объектов,
  3788 связей, 12967 портов, 87 сотрудников).
* **Рабочая БД:** `karier_db` — только чтение (revision, наличие колонки).
* **Backend:** `backend-v2` venv, `karier_test_db`; для браузерного смоука — uvicorn
  `127.0.0.1:8002` с `DATABASE_URL` из `tests/.env.test`, `ENV=dev`.
* **Frontend:** `src-v2`, Vite `vite.test.config.mjs` (5175 → proxy `/api` на 8002),
  браузер Edge headless + CDP (Chrome на стенде отсутствует — та же практика, что в t2),
  свежий профиль на прогон, вход с нуля (`000001` / admin).
* **Docker:** `docker compose build` + `up -d`; проверка `ps`, health, сайта, входа и
  `GET /api/ui/config` через nginx (8080).
* **Хеш-контроль:** SHA-256 всех файлов `backend-v2/app`, `backend-v2/tests`, `src-v2`
  (251 файл; исключены генерируемые `node_modules`, `dist`, `__pycache__`, `.pytest_cache`,
  `.vite`, `*.tsbuildinfo`) до и после всех проверок.

## 2. Сводка по критериям приёмки

| Критерий | Статус | Подтверждение |
|---|---|---|
| Хеши `app`/`tests`/`src-v2` до и после совпали; миграция 0019 up→down→up на `karier_test_db`; рабочая `karier_db` не тронута | ✅ | §4, §8: 251 файл, `diff=0`; alembic 0019 → 0018 → 0019, данные целы; `karier_db` = `0018_universal_core`, колонки `ui_modules` нет |
| Полный pytest 0 failed (≥249), tsc/build/vitest зелёные | ✅ | §3: pytest **255 passed, 3 skipped, 0 failed** (387.26 s); typecheck/build exit 0; vitest **13 files / 157 tests passed** |
| Браузер (админ): `lighting_masts=false` → виджет/фильтр исчезли, reload сохраняет, включение возвращает | ✅ | §5: 9 проверок серии LIGHTING, скриншоты 04–08; direct `/lighting` — оговорка §9 |
| `cables`/`inspections`/`defects` прячут пункты меню и дают заглушку; `schema=false` убирает «Схему»; вкладки карточки скрываются; mobile BottomNav без отключённых пунктов | ✅ | §5: серии OTHER OFF / MOBILE / заглушки; скриншоты 09–17 |
| Docker: build + up, контейнеры healthy, сайт 200, login 200; дефолт «всё включено» | ✅ | §6: 3/3 healthy, site 200, login 200, config `has_overrides=false`, все 9 true, rev 0019 |
| Отчёт с вердиктом, скриншотами «до/после» и оговорками | ✅ | этот файл, §7 (20 PNG с SHA-256), §9 |

## 3. Регресс ядра и фронтенда

### 3.1 Миграции + полный pytest (на `karier_test_db`)

Команда (эквивалент verify-команды контракта; `DATABASE_URL` явно указывает на
`karier_test_db`, чтобы alembic не затронул рабочую БД):

```powershell
cd C:\karier\karier\backend-v2
$env:DATABASE_URL = <DSN из tests/.env.test>
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m alembic downgrade -1
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m pytest -q
```

Фактический результат:

```
0019_ui_modules (head)
Running downgrade 0019_ui_modules -> 0018_universal_core ...
Running upgrade 0018_universal_core -> 0019_ui_modules ...
0019_ui_modules (head)
255 passed, 3 skipped, 717 warnings in 387.26s (0:06:27)
```

* `0 failed`; 3 skipped — известный baseline `tests/test_migrations.py` без отдельной
  БД `TEST_MIGRATION_DATABASE_URL` (цикл миграций удаляет таблицы, поэтому на общей
  тестовой БД не запускается).
* 255 passed = 249 baseline + 6 новых тестов t3 (`tests/test_ui_config.py`).

Данные тестовой БД после цикла (до → после): площадки 1 → 1, объекты 5055 → 5055,
связи 3788 → 3788, порты 12967 → 12967, сотрудники 87 → 87; `ui_modules` = `{}`.
Рабочая `karier_db`: revision `0018_universal_core`, колонки `gis.sites.ui_modules` нет
(миграция туда не применялась).

### 3.2 Frontend

```powershell
cd C:\karier\karier\src-v2
npm.cmd run typecheck   # exit 0
npm.cmd run build       # exit 0, ✓ built in 5.71s
npx.cmd vitest run      # exit 0
```

```
Test Files  13 passed (13)
     Tests  157 passed (157)
  Duration  1.83s
```

Предупреждение Vite о размере ленивых чанков (`SchemaView`/`QrScanner`) было и раньше,
на ошибку не влияет.

## 4. Хеши до/после

Манифест из 251 файла (путь + размер + SHA-256) снят до начала проверок и повторно
после всех прогонов (включая Docker-сборку):

| Манифест | Файлов | SHA-256 файла манифеста |
|---|---|---|
| до проверок (`qa40d-hashes-before.json`) | 251 | `f6a3abade466e7e68637778f09be436e9090cd34b6c812ed3aa1317af4069494` |
| после проверок (`qa40d-hashes-after.json`) | 251 | `92e215f3c351183536fe668ec704f8f0774eab5bdbe95dae61b88096bcf4f98c` |
| сравнение | — | **diff = 0** (пути и хеши совпали) |

Ключевые файлы этапа 5 (SHA-256 из манифеста):

| Файл | Размер | SHA-256 |
|---|---|---|
| `backend-v2/app/api/routers/ui_config.py` | 2590 | `81b5bff81f34b7bfa6d67c2427b48d85eda2d8c980bcbe5838341e3fd5e91723` |
| `backend-v2/app/services/ui_config.py` | 12733 | `20218c52188ef313d9a1163c28e198d1f9526be950854c4a1ed278e7ca16fe7b` |
| `backend-v2/app/schemas/ui_config.py` | 2496 | `34114663fdcb5b29f5e098f3160bd66d5c4bc1ef3354e852a8bf9b3292c6e845` |
| `backend-v2/app/api/routers/__init__.py` | 568 | `a493151720a3064ef68e314459e9bc7da106ce491a4efb4cf0bbb0868c936b53` |
| `backend-v2/app/main.py` | 9179 | `7c64a6da05f554144127fe7c363315bb419437139abe9b7ddf22b9740020037f` |
| `backend-v2/app/models/gis.py` | 23054 | `e04ddf9ca4fca215c2763fe84279444d7e0f5527791e69361c92ab19ddc8aca5` |
| `backend-v2/alembic/versions/0019_ui_modules.py` | — | `d7aa2851ffbb7f7a82434ff91a36e39aa11f122e7f7557b94c96c690d50bcbc7` |
| `backend-v2/tests/test_ui_config.py` | 23657 | `415e86355624d84c0b2c2d12510c947ea4abcdea117b61a7132755fc57a6422d` |
| `src-v2/src/lib/uiModules.tsx` | 15361 | `c157c1623b165316bdcb324f577f3baa159cf5b0727f135e0ebe47a10c6ac5b2` |
| `src-v2/src/lib/uiVisibility.ts` | 4291 | `aa65bd8c52044e6ddb2784633eae9866bba4f83d26e1665beb887dd8dc97cb37` |
| `src-v2/src/components/ModuleGate.tsx` | 3314 | `bcab0bcc6b161eb2b6e494b3e3f6502cb247bea0e8942bd09fa6843b2f1324ae` |
| `src-v2/src/components/AppShell.tsx` | 9402 | `7fef7c0e5428b917e73291a0e4105250c664fb5df01ba0af7637a4d1174e58fe` |
| `src-v2/src/components/BottomNav.tsx` | 4878 | `fa64f518fd048d8d20cf2468b3aeeb893cd2ec11fd75a060bde91a37b2d473fc` |
| `src-v2/src/components/types/UiModulesTab.tsx` | 9430 | `c89e30b00d1d5d71686aef716bc730351140c34daba6d8ef5049be1f24552f02` |
| `src-v2/src/pages/DashboardPage.tsx` | 13535 | `b6a360540110497a4258e74f38a0a66def5e56c59aefc31caa667c0bc629e27b` |
| `src-v2/src/pages/MapPage.tsx` | 72816 | `4b45681e468d2bc671575f69d0548d8244317c7f8b62615b76559f7fefdff4dc` |
| `src-v2/src/pages/TypesPage.tsx` | 27583 | `4da6106cb16eb2dd8e7c69a00be03bda1117311f0154bb82006bb727b558f7c8` |
| `src-v2/src/components/asset/AssetSheet.tsx` | 24775 | `b6957f2b6b524f6515b167ac44079751ddc495f705091e9ee0a0d5159e70c962` |
| `src-v2/src/App.tsx` | 3426 | `094edf21ecdd09574bdd2927ede401087736b1b655aa9f3c96b6f916fe13abbc` |
| `src-v2/src/main.tsx` | 1278 | `2883150fa938de9aed32dd510e32a421facb36d6695ba413cf08071d7256dbb5` |

## 5. Браузерный смоук (админ)

Стенд: `karier_test_db`, API `127.0.0.1:8002`, UI `127.0.0.1:5175`; Edge headless CDP,
свежий профиль. Скрипт проверки — `C:\karier\.tmp\qa40d-accept.mjs` (артефакт прогона,
в репозиторий не входит), машинный результат — `C:\karier\.tmp\qa40d-browser-result.json`.

**Итог: 40 проверок, 40 PASS, 0 FAIL, 0 исключений, 0 `console.error`.**
Сеть: `GET /api/ui/config` = 24 (входы/полные перезагрузки страниц), `PUT` = 4 (сохранения
через админку). После входа — ровно 1 GET.

### 5.1 Дефолт «всё включено»

* Дашборд: виджеты мачт (`dashboard-lighting-widget`), дефектов, обходов и блок
  «Мобильные объекты» на месте.
* Меню: `Дашборд | Карта | Кабели | Реестр | Обход | Дефекты | Типы | Люди | Журнал`.
* Карта: фильтры `Все/Источники/Оборудование/Мобильные/Линии/Освещение` и кнопка «Схема».
* «Типы → Интерфейс и виджеты»: 9 переключателей, все `aria-checked=true`.

### 5.2 `lighting_masts = false` (только этот модуль)

* В админке сохранён `{"lighting_masts": false, ...остальные true}`; ответ PUT применился.
* Дашборд: виджет «Мачты Освещения Мобильные» и список «Мобильные объекты» **исчезли**;
  виджеты дефектов/обходов, «Статусы оборудования», «Под напряжением» остались.
* Карта: фильтр **«Освещение» исчез**, «Линии» и кнопка «Схема» остались.
* **Reload** (`Page.reload`): виджет остаётся скрытым (состояние пришло с сервера),
  ровно один новый `GET /api/ui/config`; в админке после reload `lighting_masts=false`.
* Включение обратно: виджет, «Мобильные объекты» и фильтр «Освещение» вернулись.

### 5.3 Остальные модули (`cables`, `inspections`, `defects`, `schema`, `documents`, `photos`, `history` = false)

* Меню: `Дашборд | Карта | Реестр | Типы | Люди | Журнал` — «Кабели», «Обход», «Дефекты» скрыты.
* Дашборд: виджеты дефектов/обходов скрыты (мачты остались), базовые виджеты не пустые.
* Карта: кнопка/режим «Схема» убран, «Линии» остаются.
* Прямые URL: `/cables`, `/inspections`, `/defects`, `/map?view=schema` — заглушка
  «Модуль отключён» с подписью модуля и кнопкой «На главную» (скриншоты 10–13).
* Карточка объекта (реестр → первая карточка): вкладки «Фото», «Документы», «История»
  скрыты, «Паспорт» остался.
* Mobile 390×844: BottomNav `Главная | Карта | Ещё` (без «Схема»/«Обходы»), в «Ещё» нет
  «Кабелей»/«Дефектов», прямой `/cables` — заглушка.
* Восстановление всех 9 модулей: меню, виджеты, вкладки карточки вернулись, схема
  открывается (93 узла React Flow).

### 5.4 Полный список проверок

| # | Проверка | Результат |
|---|---|---|
| 1 | Вход админа, GET config = 1 | PASS |
| 2–4 | ALL ON: виджет мачт, виджеты дефектов/обходов, «Мобильные объекты» | PASS |
| 5 | ALL ON: меню с Кабелями/Обходом/Дефектами | PASS |
| 6 | ALL ON: фильтры «Линии»/«Освещение» + «Схема» | PASS |
| 7 | ALL ON: админ-вкладка, 9 переключателей включены | PASS |
| 8 | `lighting_masts=false` сохранён, остальные 8 true | PASS |
| 9–11 | LIGHTING OFF: виджет, «Мобильные объекты» скрыты; остальное цело | PASS |
| 12–13 | LIGHTING OFF: фильтр «Освещение» исчез, «Линии»/«Схема» остались | PASS |
| 14 | `/lighting` без белого экрана (catch-all → `/`, оговорка §9) | PASS |
| 15–16 | После reload виджет скрыт; ровно +1 GET конфигурации | PASS |
| 17 | Админка после reload: `lighting_masts=false` | PASS |
| 18–20 | LIGHTING ON: виджет/«Мобильные объекты»/фильтр вернулись | PASS |
| 21 | OTHER OFF: 7 модулей сохранены false | PASS |
| 22–23 | Меню без Кабелей/Обхода/Дефектов, базовые пункты на месте | PASS |
| 24–25 | Виджеты дефектов/обходов скрыты, дашборд не пустой | PASS |
| 26 | Карта: «Схема» убрана, «Линии» остаются | PASS |
| 27 | Заглушка `/cables` | PASS |
| 28 | Заглушка `/inspections` | PASS |
| 29 | Заглушка `/defects` | PASS |
| 30 | Заглушка `/map?view=schema` | PASS |
| 31–32 | Карточка: нет Фото/Документов/Истории, «Паспорт» остался | PASS |
| 33–34 | Mobile 390×844: BottomNav без «Схема»/«Обходы», база на месте | PASS |
| 35 | Mobile «Ещё»: нет Кабелей/Дефектов | PASS |
| 36 | Mobile прямой `/cables` → заглушка | PASS |
| 37 | RESTORE: все 9 модулей включены | PASS |
| 38 | RESTORE: меню и виджеты вернулись | PASS |
| 39 | RESTORE: схема открывается (93 узла) | PASS |
| 40 | RESTORE: вкладки карточки вернулись | PASS |

После прогона `gis.sites.ui_modules` тестовой площадки сброшен в `{}` (дефолт «всё включено»).

## 6. Docker

```powershell
cd C:\karier\karier
docker compose build    # karier-api:latest, karier-web:latest — Built
docker compose up -d    # api/web Recreated, db Running
docker compose ps
```

```
karier-api-1   karier-api   Up (healthy)   8000/tcp
karier-db-1    postgres:18 Up (healthy)   5432/tcp
karier-web-1   karier-web   Up (healthy)   0.0.0.0:8080->80/tcp
```

Проверки через nginx (`http://127.0.0.1:8080`):

| Проверка | Результат |
|---|---|
| `GET /` | **200**, HTML 1059 байт, есть `id="root"` |
| `GET /api/health/ready` | 200, `{"status":"ok","database":"ok"}` |
| `POST /api/auth/login` (`000001`/admin) | 200, `mfa_required=false`, `role=admin` |
| `GET /api/ui/config` (admin) | 200, `version=1`, `catalog_version=2026-12-06.1`, `has_overrides=false`, все 9 модулей `true` |
| `docker compose exec api alembic current` | `0019_ui_modules (head)` |

Docker-стек использует собственную БД в контейнере `karier-db-1`, поэтому проверка
дефолта там не затрагивает рабочую `karier_db` на хосте.

## 7. Скриншоты

Каталог `docs/team/40d-shots/` — 20 PNG (Edge, 1440×1000; мобильные — 390×844).
Скриншоты «до/после»: 01 → 05 (дашборд), 02 → 06 (карта), 04 (админка),
10–13 (заглушки), 14 (карточка), 15–17 (мобильный), 18–20 (восстановление).

| Файл | Размер | SHA-256 |
|---|---|---|
| `01-desktop-dashboard-all-on.png` | 98899 | `517c057e8ffb7ec0e36a8ba1746a7f422f8c29baa74c01ed83ab1291dc153fb9` |
| `02-desktop-map-all-on.png` | 2154677 | `c81415a91c0bf150a78223579649e824c42f56762d5e7223c5719ec135e63bbf` |
| `03-desktop-admin-ui-tab-all-on.png` | 99875 | `99ad068b87e71831b298b2c2d6d5af1928f78d235e1e6294ed01b6833419ef6c` |
| `04-desktop-admin-lighting-off.png` | 99670 | `622f5fe0141e1dbb02d90a17f334e8f49e7674f2fb2bb4ff018f8d644cd6eef0` |
| `05-desktop-dashboard-lighting-off.png` | 69941 | `ec0077e05d8c4c65e36c6be6a64b784fdc12a4c636e329a5cc87f11143b98b4f` |
| `06-desktop-map-lighting-off.png` | 2158902 | `832c9f233553ba6c51c3a1687ee3943f0b4e3f180f213ffc22ef5059cc1ea085` |
| `07-desktop-dashboard-lighting-off-reload.png` | 69941 | `ec0077e05d8c4c65e36c6be6a64b784fdc12a4c636e329a5cc87f11143b98b4f` |
| `08-desktop-dashboard-lighting-restored.png` | 100843 | `4e8da8e36eb220f676b9d3cbe30d87a0310960ba604f4a703cbbd2d52a0bafc6` |
| `09-desktop-dashboard-other-modules-off.png` | 89312 | `5ec7a9bad755d3c596b0f8e8de78c93d45a8515adf4c0360d4fe990c0a9dc938` |
| `10-desktop-stub-cables.png` | 35321 | `4bb86bc2a61af1e2d2582d63d11cd9f1bf9ace1379d4bab72184e7373b09b1bb` |
| `11-desktop-stub-inspections.png` | 34935 | `5bab42816cadcb7f71b065f1a1e9706a7c992e9d0d838484fcbc3a7abbacf804` |
| `12-desktop-stub-defects.png` | 34509 | `7dfe790fe25a906d1ab10a17c1a836af5eb942e950f796bd57b2663062cebc0e` |
| `13-desktop-stub-schema.png` | 36327 | `13ad562e72c6a6dad813bd3ec0235c009f7d2360b1db9dbc5243e7dc274e2427` |
| `14-desktop-asset-card-tabs-off.png` | 1409855 | `fcd830c99e0f311775e50f8b80d4b1d5deeb40e3f5541a3b6dc99739704628fd` |
| `15-mobile-dashboard-modules-off.png` | 136849 | `00d7dfbab875859aded3db3471a6fad0010097a0c047d4fd94be1a7e241324ec` |
| `16-mobile-more-modules-off.png` | 113245 | `7a86a387a437d8e339580782b609408485ae2601f6270b42cf35d1afacff0138` |
| `17-mobile-stub-cables.png` | 70686 | `20c82fc0fa231f7bb21c261bd6699e76782dee986f6812b81131af4da1c435b0` |
| `18-desktop-dashboard-all-restored.png` | 98951 | `2798724b066a02d57e9896eaebddabd0548de171edc1a3dd022058be8b2f0c28` |
| `19-desktop-schema-restored.png` | 130172 | `868bce3d265aa857dafe98f9e2567a3e1784a7ae32267253ee175bdc6238bba9` |
| `20-desktop-asset-card-tabs-restored.png` | 1410351 | `310d9fd5beb0c15397515d480056f0b2459fa68f8188e78a58f39fd71a25414b` |

Примечание: 05 и 07 совпадают по хешу — после reload состояние визуально идентично
(это и есть проверка сохранения); 10–12, 17, 20 побайтно совпали со скриншотами t2,
что ожидаемо для того же UI.

## 8. Проверка неизменности кода

* Манифест 251 файла `backend-v2/app` + `backend-v2/tests` + `src-v2` до/после: **diff = 0**.
* Исключены только генерируемые артефакты (`node_modules`, `dist`, `__pycache__`,
  `.pytest_cache`, `.vite`, `*.tsbuildinfo`); исходники, тесты, конфиги и `package-lock.json`
  не менялись.
* За время приёмки ничего не исправлялось: все действия — чтение, миграции на тестовой БД,
  запуск тестов/сборок, браузерные проверки и Docker build/up.

## 9. Оговорки и границы

1. **`lighting_masts` без собственного маршрута.** Модуль управляет виджетом дашборда и
   фильтром карты «Освещение»; отдельного пункта меню и маршрута у него нет. Поэтому
   прямой `/lighting` не является маршрутом приложения: catch-all `App.tsx` уводит на `/`
   (белого экрана/ошибки нет). Заглушка «Модуль отключён» реализована для маршрутных
   модулей: `/cables`, `/inspections`, `/defects`, `/map?view=schema` — все проверены.
   Это соответствует объёму t2, но формулировку «прямой `/lighting` показывает заглушку»
   надо читать как «для модулей, у которых есть маршрут».
2. **Миграционный цикл — только тестовая БД.** Alembic берёт URL из `DATABASE_URL`;
   чтобы `upgrade head` не применил 0019 к рабочей `karier_db`, команды выполнялись с
   явным DSN `karier_test_db` (fail-fast в `conftest.py` это же и требует). Рабочая БД
   осталась на `0018_universal_core`, колонки `ui_modules` нет.
3. **Браузерный смоук — на тестовом стенде.** Модульные переключатели проверялись на
   `karier_test_db` через `vite.test.config.mjs` (5175 → 8002), а не на Docker-стеке:
   так рабочая БД гарантированно не затрагивается. Docker-стек проверен отдельно
   (health/сайт/вход/дефолт конфигурации), без переключения модулей в его БД.
4. **Дефолт и первичная отрисовка.** Пока `/api/ui/config` грузится, провайдер применяет
   дефолт «всё включено» (требование обратной совместимости), поэтому на медленной сети
   возможен кратковременный показ раздела до применения флагов; после ответа GET
   маршрут-гейт показывает заглушку. Это осознанное решение t2, не регресс.
5. **Среда браузера.** Chrome на стенде отсутствует; использован Edge headless + CDP
   (`Edg/158`, свежий профиль). Поведение Chromium-семейства идентично, но это не
   Safari/Firefox.
6. **Тестовая БД после прогона.** `ui_modules` тестовой площадки возвращён в `{}`;
   записи `ui.config_updated` в append-only аудите остались (удаление запрещено
   триггером), как и в t1/t2/t3.
7. **Docker-образы пересобраны** (`karier-api:latest`, `karier-web:latest`), контейнеры
   api/web пересозданы; контейнер БД `karier-db-1` не пересоздавался, его данные
   сохранились (healthcheck healthy).

## 10. Заключение

Этап 5 «Динамический UI» **принят**: модульная конфигурация (`sites.ui_modules`,
`GET/PUT /api/ui/config`), админ-вкладка с 9 переключателями, динамические дашборд/меню/
карта/вкладки карточки, заглушки отключённых модулей и обратная совместимость
(по умолчанию всё включено) подтверждены на API, в браузере (desktop + mobile) и в
Docker. Регресс ядра и фронтенда отсутствует, рабочая БД и исходники не изменены.
