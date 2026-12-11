# Запуск Karier GIS в Visual Studio Code

Инструкция для Windows. Проект уже подготовлен: есть `backend-v2/venv`, `src-v2/node_modules`, локальный PostgreSQL 18 и файлы `.env`. Ниже — три способа запуска: быстрый стек, отладка и Docker.

## 0. Что должно быть установлено

| Компонент | Где взять / проверить |
|---|---|
Visual Studio Code | <https://code.visualstudio.com/> |
Python 3.14 + venv проекта | уже есть: `backend-v2\venv\Scripts\python.exe` |
Node.js 22+ | уже есть (`node --version`); для Vite нужен Node 18+ |
PostgreSQL 18 (портативный) | уже есть: `C:\karier\.local\pg18`, запускается скриптом стека |
Docker Desktop (опционально) | для варианта C; должен быть запущен |
Расширения VS Code | предложатся автоматически из `.vscode/extensions.json` |

## 1. Откройте правильную папку

В VS Code: **File → Open Folder…** → выберите

```
C:\karier\karier
```

Не открывайте `C:\karier` (там лежат только локальные скрипты, БД и бэкапы) и не открывайте отдельно `backend-v2`/`src-v2` — задачи и отладка рассчитаны на корень проекта.

При первом открытии нажмите **Trust** (доверять авторам), иначе не заработают задачи и терминал.

## 2. Установите рекомендованные расширения

VS Code покажет уведомление «Recommended extensions» → **Install All**. Либо вручную (Ctrl+Shift+X):
- **Python** (`ms-python.python`), **Pylance**, **Python Debugger**;
- **Docker** (`ms-azuretools.vscode-docker`);
- **Tailwind CSS IntelliSense**, **ESLint**, **Prettier**;
- **YAML**, **GitLens** — по желанию.

## 3. Выберите интерпретатор Python

1. `Ctrl+Shift+P` → **Python: Select Interpreter**.
2. Укажите:

```
C:\karier\karier\backend-v2\venv\Scripts\python.exe
```

В статус-баре внизу справа должен появиться Python 3.14 (venv). Если интерпретатор не находится — проверьте, что файл существует, и повторите.

## 4. Проверьте окружение (один раз)

- `backend-v2\.env` — существует и содержит `DATABASE_URL`, `SECRET_KEY` (файл в `.gitignore`, в репозиторий не попадает);
- `backend-v2\tests\.env.test` — DSN тестовой БД `karier_test_db`;
- PostgreSQL слушает `127.0.0.1:5432`;
- при необходимости: `backend-v2\venv\Scripts\python.exe -m pip install -r backend-v2\requirements.txt` (обычно уже установлено).

Проверить БД и стек можно задачей **«Стек: статус»** (см. ниже).

## 5. Вариант A — быстрый запуск всего стека (рекомендуется)

Меню **Terminal → Run Task…** → **«Стек: запуск (PostgreSQL + API + Vite)»**.

Что произойдёт:
1. запустится PostgreSQL (порт **5432**);
2. API FastAPI (порт **8001**, документация <http://127.0.0.1:8001/docs>);
3. Vite dev-сервер (порт **5174**).

Откройте в браузере: **<http://127.0.0.1:5174/>**
Вход: `000001` / `admin` (демо-администратор; в рабочей БД это «Иванов Иван Иванович»).

Полезные задачи:
- **«Стек: статус»** — проверить, что порты 5432/8001/5174 слушают;
- **«Стек: остановить»** — остановить всё;
- **«Стек: перезапустить»** — после изменения `.env`.

> С этого момента API и Vite работают в фоне, переживают закрытие терминала. Это самый простой путь «просто посмотреть сайт».

## 6. Вариант B — отладка API и фронтенда в VS Code

Нужны точка останова в Python и горячая перезагрузка фронтенда.

1. Остановите фоновый стек: **«Стек: остановить»** (освободит порты 8001 и 5174).
2. Запустите только БД: **«БД: PostgreSQL старт»**.
3. Нажмите **F5** и выберите **«API: FastAPI (порт 8001)»** — API запустится под отладчиком (точки останова в `backend-v2/app` работают).
4. Запустите **«Frontend: Vite dev»** (Terminal → Run Task…).
5. Откройте <http://127.0.0.1:5174/>.

Есть готовая составная конфигурация **«Отладка: API + Frontend»** — она поднимает оба процесса сразу (PG должен быть уже запущен).

Проверка отладки: поставьте точку останова в `backend-v2/app/api/routers/auth.py` в функции логина, войдите на сайте — выполнение остановится в VS Code.

Остановка: Shift+F5 для API, Ctrl+C в терминале Vite.

## 7. Вариант C — Docker (production-подобный запуск)

1. Запустите **Docker Desktop** и дождитесь статуса Running.
2. **Terminal → Run Task… → «Docker: собрать и поднять»**.
3. Откройте **<http://localhost:8080/>** (nginx + собранный SPA, API внутри compose).
4. Остановить: **«Docker: остановить»** (`docker compose down`; данные в томах сохраняются; `down -v` удалит БД — не используйте без необходимости).

Важно: Docker-стенд использует **свою** базу в томе, а не локальную `karier_db` из варианта A/B. Для разработки удобнее A/B, для демонстрации — C.

## 8. Тесты

| Что | Как запустить | Ожидаемо |
|---|---|---|
Backend, все | Run Task **«Тесты: backend pytest»** | 255 passed, 3 skipped |
Backend, файл | открыть тест → F5 → **«Тесты: pytest (текущий файл)»** | по файлу |
Frontend | Run Task **«Тесты: frontend vitest»** | 157 passed |
Frontend CI | Run Task **«Проверки: frontend CI»** | typecheck + build + test |

Тесты backend идут только на `karier_test_db`. Если база «пустая» или сломана — Run Task **«БД: пересобрать тестовую (test-db-reset)»** (несколько минут; пересоздаёт канонический датасет). Не запускайте два pytest одновременно — они делят одну тестовую БД.

## 9. Структура проекта

```
karier/
├─ backend-v2/            # FastAPI + SQLAlchemy + Alembic
│  ├─ app/                # код API (routers, services, models, schemas)
│  ├─ alembic/versions/   # миграции 0001…0019
│  ├─ tests/              # pytest (255 тестов)
│  ├─ seed*.py            # демо-данные
│  └─ venv/               # Python 3.14 окружение
├─ src-v2/                # React 18 + TypeScript + Vite
│  ├─ src/                # страницы, компоненты, lib
│  └─ package.json
├─ deploy/                # nginx.conf
├─ docs/                  # ТЗ, отчёты, инструкции, презентация
├─ patent_application/    # пакет для Роспатента
├─ .vscode/               # настройки, задачи, отладка
├─ docker-compose.yml
└─ build_presentation.py  # генератор презентации
```

## 10. Частые проблемы

| Симптом | Причина и решение |
|---|---|
`Python interpreter not found` | Не выбран интерпретатор: Ctrl+Shift+P → Python: Select Interpreter → `backend-v2\venv\Scripts\python.exe` |
Порт 8001/5174 занят | Запущен фоновый стек: **«Стек: остановить»**, затем снова F5/задача |
`Connection refused` к БД | PostgreSQL не запущен: **«БД: PostgreSQL старт»**; проверьте порт 5432 |
Vite: `ECONNREFUSED 127.0.0.1:8001` | API не запущен или упал: смотрите терминал API, `backend-v2\.env` |
401/403 после входа | Неверный табномер/пароль или протух токен: перелогиньтесь; проверьте, что БД не пустая |
422 при создании объекта | Не заполнены обязательные поля паспорта — смотрите сообщение под полем |
`pytest` падает на подключении | Нет `tests\.env.test` или неверный DSN: восстановите файл / запустите reset |
PowerShell блокирует скрипт | Задачи уже запускаются с `-ExecutionPolicy Bypass`; вручную: `powershell -ExecutionPolicy Bypass -File ...` |
Docker: `daemon not running` | Запустите Docker Desktop и повторите задачу |
`ModuleNotFoundError: debugpy` | `backend-v2\venv\Scripts\python.exe -m pip install debugpy` |

## 11. Горячие клавиши

- **F5** — запуск/продолжить отладку, **Shift+F5** — остановить;
- **Ctrl+Shift+B** — задачи сборки (если настроены);
- **Ctrl+Shift+P** — командная палитра;
- **Ctrl+`** — встроенный терминал;
- **Ctrl+Shift+E** — проводник, **Ctrl+Shift+F** — поиск по проекту.

## 12. Файлы конфигурации VS Code

| Файл | Что задаёт |
|---|---|
`.vscode/settings.json` | интерпретатор, pytest, исключения поиска, терминал |
`.vscode/extensions.json` | рекомендованные расширения |
`.vscode/launch.json` | F5: API, тесты, Vite, браузер; составная конфигурация |
`.vscode/tasks.json` | стек, PostgreSQL, тесты, Docker, проверки |

> Пути в конфигурациях абсолютные (`C:\karier\...`) под эту машину. При переносе проекта на другой компьютер поправьте `python.defaultInterpreterPath`, `envFile` и пути к `stack.ps1`/`pg_ctl.exe`.

---

**Самый короткий путь:** открыть `C:\karier\karier` → выбрать интерпретатор → Run Task **«Стек: запуск»** → <http://127.0.0.1:5174/> → войти `000001/admin`.
