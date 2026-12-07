#!/usr/bin/env python
"""Проверка демо-данных: в сид-скриптах, тестах и отчётах не должно быть
вымышленных «нелепых» ФИО/контактов, которые попадают на скриншоты и защиту.

Запуск: python backend-v2/scripts/check_demo_data.py
CI: шаг перед pytest. Возвращает 1 при находке, 0 если чисто.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

#: Паттерны-артефакты. Список осознанно узкий, чтобы не ловить обычные слова
#: («администраторов» в прозе) — ищем именно вымышленные имена/адреса.
FORBIDDEN = [
    "Администраторов Админ",
    "Админ Админович",
    "Админович",
    "Тестов Тест",
    "Тестович",
    "test@test",
    "admin@test",
    "user@test",
]

SCAN_GLOBS = [
    "backend-v2/seed*.py",
    "backend-v2/tests/*.py",
    "backend-v2/scripts/*.py",
    "docs/team/*.md",
    "docs/*.md",
]


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    problems: list[tuple[str, int, str]] = []

    for pattern in SCAN_GLOBS:
        for path in sorted(repo.glob(pattern)):
            if not path.is_file():
                continue
            # сам скрипт содержит паттерны в списке — его пропускаем
            if path.resolve() == Path(__file__).resolve():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(text.splitlines(), start=1):
                for needle in FORBIDDEN:
                    if needle in line:
                        problems.append((str(path.relative_to(repo)), lineno, line.strip()[:140]))
                        break

    if problems:
        print("Найдены вымышленные демо-данные (запрещённые паттерны):")
        for rel, lineno, fragment in problems:
            print(f"  {rel}:{lineno}: {fragment}")
        print("\nЗамените на нейтральные значения (Иванов Иван Иванович, admin@example.com и т.п.).")
        return 1

    print(f"OK: вымышленных имён/контактов не найдено ({len(FORBIDDEN)} паттернов, {len(SCAN_GLOBS)} масок).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
