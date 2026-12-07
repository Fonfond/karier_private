# -*- coding: utf-8 -*-
"""Подготовка депонируемого архива исходного кода Karier GIS.

Запуск из корня проекта:
    python patent_application/deposit/prepare_deposit.py

Создаёт:
    patent_application/deposit/Karier_GIS_source.zip  — архив исходников
    patent_application/deposit/manifest.txt           — список файлов + SHA-256
    patent_application/deposit/SHA256.txt             — хэш архива

В архив попадает только исходный код и конфигурация сборки; секреты, .env,
виртуальные окружения, node_modules, dist, var, backups, .git исключены.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
ARCHIVE = OUT_DIR / "Karier_GIS_source.zip"
MANIFEST = OUT_DIR / "manifest.txt"
SHA_FILE = OUT_DIR / "SHA256.txt"

INCLUDE_DIRS = [
    "backend-v2/app",
    "backend-v2/alembic",
    "backend-v2/scripts",
    "src-v2/src",
    "src-v2/public",
    "deploy",
]

INCLUDE_FILES = [
    "backend-v2/requirements.txt",
    "backend-v2/pytest.ini",
    "backend-v2/entrypoint.sh",
    "backend-v2/Dockerfile",
    "backend-v2/.dockerignore",
    "backend-v2/seed.py",
    "backend-v2/seed_gis.py",
    "backend-v2/seed_topology.py",
    "backend-v2/seed_schema_blocks.py",
    "backend-v2/seed_demo.py",
    "backend-v2/seed_demo_sketch.py",
    "backend-v2/seed_break_glass.py",
    "src-v2/package.json",
    "src-v2/package-lock.json",
    "src-v2/index.html",
    "src-v2/vite.config.ts",
    "src-v2/vite.config.js",
    "src-v2/tsconfig.json",
    "src-v2/tsconfig.app.json",
    "src-v2/tsconfig.node.json",
    "src-v2/Dockerfile",
    "src-v2/.dockerignore",
    "docker-compose.yml",
    "build_presentation.py",
]

EXCLUDE_PARTS = {
    "node_modules", "venv", ".venv", "dist", "var", ".git", "__pycache__",
    "backups", ".local", ".tmp", ".pytest_cache", ".mypy_cache", "coverage",
}

EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".map", ".log", ".coverage", ".zip", ".dump"}
EXCLUDE_NAMES = {".env", ".env.test", ".env.local", ".DS_Store"}


def is_excluded(path: Path) -> bool:
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return True
    if path.name in EXCLUDE_NAMES:
        return True
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return True
    return False


def iter_files() -> list[Path]:
    files: list[Path] = []
    for rel in INCLUDE_DIRS:
        base = ROOT / rel
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and not is_excluded(path.relative_to(ROOT)):
                files.append(path)
    for rel in INCLUDE_FILES:
        path = ROOT / rel
        if path.is_file() and not is_excluded(path.relative_to(ROOT)):
            files.append(path)
    # стабильный порядок и без дублей
    unique = {p.resolve(): p for p in files}
    return sorted(unique.values(), key=lambda p: p.relative_to(ROOT).as_posix())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    files = iter_files()
    total_bytes = sum(p.stat().st_size for p in files)

    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            zf.write(path, arcname=f"Karier_GIS/{rel}")

    lines = [
        "Karier GIS — список депонируемых файлов исходного кода",
        f"Сформирован: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"Файлов: {len(files)}",
        f"Суммарный объём исходников: {total_bytes} байт",
        f"Архив: {ARCHIVE.name} ({ARCHIVE.stat().st_size} байт)",
        "",
        "Относительный путь\tРазмер, байт\tSHA-256",
    ]
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        lines.append(f"{rel}\t{path.stat().st_size}\t{sha256_file(path)}")
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf-8")

    archive_hash = sha256_file(ARCHIVE)
    SHA_FILE.write_text(
        f"{archive_hash}  {ARCHIVE.name}\n"
        f"# files={len(files)} source_bytes={total_bytes} archive_bytes={ARCHIVE.stat().st_size}\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "archive": str(ARCHIVE),
        "files": len(files),
        "source_bytes": total_bytes,
        "archive_bytes": ARCHIVE.stat().st_size,
        "sha256": archive_hash,
        "manifest": str(MANIFEST),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
