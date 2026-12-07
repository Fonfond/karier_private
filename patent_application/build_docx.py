# -*- coding: utf-8 -*-
"""Сборка DOCX-версий документов патентной заявки из Markdown.

Запуск из корня проекта:
    python patent_application/build_docx.py
Результат: patent_application/docx/*.docx
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

BASE = Path(__file__).resolve().parent
OUT = BASE / "docx"
OUT.mkdir(exist_ok=True)

DOCS = [
    "README_patent.md",
    "00_Чек-лист.md",
    "01_Заявление.md",
    "02_Реферат.md",
    "03_Описание.md",
    "04_Список_материалов.md",
    "05_Инструкция_архив.md",
    "06_Патент_на_изобретение.md",
    "07_Согласие_автора.md",
]

INLINE_BOLD = re.compile(r"\*\*(.+?)\*\*")
INLINE_CODE = re.compile(r"`([^`]+)`")


def add_runs(paragraph, text: str) -> None:
    """Добавить текст с поддержкой **жирного** и `кода`."""
    text = text.replace("`", "")
    pos = 0
    for match in INLINE_BOLD.finditer(text):
        if match.start() > pos:
            run = paragraph.add_run(text[pos:match.start()])
            run.font.name = "Times New Roman"
            run.font.size = Pt(12)
        run = paragraph.add_run(match.group(1))
        run.bold = True
        run.font.name = "Times New Roman"
        run.font.size = Pt(12)
        pos = match.end()
    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        run.font.name = "Times New Roman"
        run.font.size = Pt(12)


def convert(md_path: Path, docx_path: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(1.5)

    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)

    lines = md_path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        # таблица
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            header = [c.strip() for c in stripped.strip("|").split("|")]
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            table = doc.add_table(rows=1, cols=len(header))
            table.style = "Table Grid"
            for idx, cell_text in enumerate(header):
                cell = table.rows[0].cells[idx]
                cell.text = ""
                add_runs(cell.paragraphs[0], cell_text)
                for run in cell.paragraphs[0].runs:
                    run.bold = True
            for row in rows:
                cells = table.add_row().cells
                for idx, cell_text in enumerate(row[: len(header)]):
                    cells[idx].text = ""
                    add_runs(cells[idx].paragraphs[0], cell_text)
            continue

        if not stripped:
            i += 1
            continue

        if stripped.startswith("# "):
            p = doc.add_heading(level=1)
            add_runs(p, stripped[2:])
        elif stripped.startswith("## "):
            p = doc.add_heading(level=2)
            add_runs(p, stripped[3:])
        elif stripped.startswith("### "):
            p = doc.add_heading(level=3)
            add_runs(p, stripped[4:])
        elif stripped.startswith("- [ ]"):
            p = doc.add_paragraph(style="List Bullet")
            add_runs(p, "☐ " + stripped[5:].strip())
        elif stripped.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            add_runs(p, stripped[2:])
        elif re.match(r"^\d+\.\s", stripped):
            p = doc.add_paragraph(style="List Number")
            add_runs(p, re.sub(r"^\d+\.\s", "", stripped))
        elif stripped.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1)
            add_runs(p, stripped[2:])
            for run in p.runs:
                run.italic = True
        elif stripped.startswith("```"):
            i += 1
            code_lines = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            p = doc.add_paragraph()
            run = p.add_run("\n".join(code_lines))
            run.font.name = "Consolas"
            run.font.size = Pt(9)
        elif stripped in {"---", "***"}:
            doc.add_paragraph("―" * 30).alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            p = doc.add_paragraph()
            add_runs(p, stripped)
        i += 1

    doc.save(docx_path)
    print(f"OK: {docx_path.name}")


def main() -> int:
    for name in DOCS:
        md_path = BASE / name
        if md_path.is_file():
            convert(md_path, OUT / (md_path.stem + ".docx"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
