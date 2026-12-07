# -*- coding: utf-8 -*-
"""Генератор финальной презентации Karier GIS для Кайдзен-комитета.

Запуск:
    python build_presentation.py
Результат:
    Karier_GIS_Presentation.pptx в корне проекта.

Требования: python-pptx, Pillow (для подгонки размеров изображений).
Все изображения ищутся по относительным путям; если файла нет — рисуется
аккуратная заглушка, презентация всё равно собирается.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "Karier_GIS_Presentation.pptx"

BG = RGBColor(0x0B, 0x10, 0x14)
TEXT = RGBColor(0xE6, 0xED, 0xF3)
ACCENT = RGBColor(0x4C, 0x9A, 0xFF)
GREEN = RGBColor(0x2F, 0xBF, 0x71)
MUTED = RGBColor(0x8A, 0x9B, 0xA8)
CARD = RGBColor(0x12, 0x1A, 0x21)
CARD2 = RGBColor(0x16, 0x20, 0x29)
LINE = RGBColor(0x23, 0x30, 0x3B)

W, H = 13.333, 7.5
FONT = "Segoe UI"

IMAGES = {
    "dashboard": [
        "docs/team/42-defense-shots/01-dashboard-desktop.png",
        "docs/team/40d-shots/01-desktop-dashboard-all-on.png",
        "docs/team/39d-shots/01-dashboard-site.png",
    ],
    "admin": [
        "docs/team/40b-shots/03-desktop-admin-ui-tab.png",
        "docs/team/42-defense-shots/02-admin-ui-modules.png",
        "docs/team/40d-shots/03-desktop-admin-ui-tab-all-on.png",
    ],
    "schema": [
        "docs/team/42-defense-shots/08-schema.png",
        "docs/team/40d-shots/19-desktop-schema-restored.png",
        "docs/team/38b-shots/after-02-desktop-1440x900.png",
    ],
    "mobile": [
        "docs/team/42-defense-shots/10-mobile-defects.png",
        "docs/team/40b-shots/13-mobile-dashboard-modules-off.png",
        "docs/team/38b-shots/after-01-schema-mobile.png",
    ],
}


def find_image(kind: str) -> Path | None:
    for rel in IMAGES[kind]:
        path = ROOT / rel
        if path.is_file():
            return path
    return None


prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)
BLANK = prs.slide_layouts[6]


def new_slide():
    slide = prs.slides.add_slide(BLANK)
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG
    bg.line.fill.background()
    return slide


def box(slide, x, y, w, h, fill=CARD, line=None, radius=True, radius_adj=0.08):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        try:
            shp.adjustments[0] = radius_adj
        except Exception:
            pass
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(0.75)
    shp.shadow.inherit = False
    return shp


def text(slide, x, y, w, h, runs, *, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         spacing=1.0, margins=(0, 0, 0, 0)):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left, tf.margin_right, tf.margin_top, tf.margin_bottom = [Inches(m) for m in margins]
    first_para = True
    for item in runs:
        txt, size, bold, color = item[0], item[1], item[2], item[3]
        space_before = item[4] if len(item) > 4 else 0
        p = tf.paragraphs[0] if first_para else tf.add_paragraph()
        first_para = False
        p.alignment = align
        p.space_before = Pt(space_before)
        p.space_after = Pt(0)
        p.line_spacing = spacing
        run = p.add_run()
        run.text = txt
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def kicker(slide, label, y=0.36):
    box(slide, 0.7, y + 0.05, 0.12, 0.18, fill=ACCENT, radius=False)
    text(slide, 0.95, y, 8.5, 0.3, [(label.upper(), 10.5, True, ACCENT)])


def title(slide, value, subtitle=None):
    text(slide, 0.7, 0.68, 11.9, 0.85, [(value, 31, True, TEXT)])
    if subtitle:
        text(slide, 0.7, 1.45, 11.6, 0.45, [(subtitle, 13.5, False, MUTED)])


def bullet(slide, x, y, w, text_value, *, size=14.5, color=TEXT, dot=ACCENT, gap=0.5):
    d = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y + 0.09), Inches(0.11), Inches(0.11))
    d.fill.solid()
    d.fill.fore_color.rgb = dot
    d.line.fill.background()
    text(slide, x + 0.28, y, w - 0.28, gap, [(text_value, size, False, color)])


def stat_card(slide, x, y, w, h, value, label, accent=ACCENT, value_size=34):
    box(slide, x, y, w, h, fill=CARD, line=LINE)
    text(slide, x + 0.24, y + 0.22, w - 0.4, 0.7, [(value, value_size, True, accent)])
    text(slide, x + 0.24, y + 0.22 + value_size / 72 * 1.15, w - 0.4, h - 0.5,
         [(label, 11, False, MUTED)], spacing=0.95)


def picture(slide, kind, x, y, w, h, caption=None, border=LINE):
    path = find_image(kind)
    box(slide, x, y, w, h, fill=CARD2, line=border, radius=False)
    if path is None:
        text(slide, x, y + h / 2 - 0.2, w, 0.4, [("Скриншот недоступен", 14, False, MUTED)],
             align=PP_ALIGN.CENTER)
    else:
        with Image.open(path) as img:
            iw, ih = img.size
        scale = min((w - 0.12) / iw, (h - 0.12) / ih)
        dw, dh = iw * scale, ih * scale
        px = x + (w - dw) / 2
        py = y + (h - dh) / 2
        slide.shapes.add_picture(str(path), Inches(px), Inches(py), Inches(dw), Inches(dh))
    if caption:
        text(slide, x, y + h + 0.12, w, 0.5, [(caption, 10.5, False, MUTED)], spacing=0.95)


# ---------------------------------------------------------------- 1. Титул
s = new_slide()
box(s, 0, 0, W, H, fill=BG, radius=False)
box(s, 0, 0, 0.16, H, fill=ACCENT, radius=False)
box(s, 0.9, 1.15, 4.6, 0.06, fill=GREEN, radius=False)
text(s, 0.9, 1.35, 11.6, 0.4, [("KARIER GIS · КАЙДЗЕН 2026", 12, True, GREEN)])
text(s, 0.9, 1.85, 11.5, 1.9, [
    ("Karier GIS: Единая цифровая\nплатформа управления активами", 40, True, TEXT),
], spacing=1.02)
text(s, 0.9, 3.95, 11.4, 1.1, [
    ("Импортозамещение, офлайн-работа и Low-code\nдля всех служб холдинга", 19, False, ACCENT),
], spacing=1.1)
box(s, 0.9, 5.45, 5.6, 0.02, fill=LINE, radius=False)
text(s, 0.9, 5.65, 6.0, 0.9, [
    ("Команда проекта Karier GIS", 13, True, TEXT),
    ("Служба главного энергетика · Декабрь 2026", 11.5, False, MUTED, 6),
])
text(s, 9.3, 5.65, 3.2, 1.0, [
    ("255+ тестов", 13, True, GREEN),
    ("Docker · PWA · Low-code", 11, False, MUTED, 5),
], align=PP_ALIGN.RIGHT)

# ---------------------------------------------------------------- 2. Проблема
s = new_slide()
kicker(s, "Проблема")
title(s, "Информация есть, но её нет под рукой", "Разрозненные данные, бумажные обходы и «слепые» зоны без связи")
cards = [
    ("до 20 мин", "на поиск информации\nоб одном объекте", ACCENT),
    ("×2", "двойной ввод данных:\nтипы и объекты отдельно", ACCENT),
    ("0", "связи в глубоких\nгоризонтах", ACCENT),
]
for i, (v, l, c) in enumerate(cards):
    stat_card(s, 0.7 + i * 4.15, 2.15, 3.85, 1.75, v, l, c, 38)
bullet(s, 0.75, 4.3, 12.0, "Бумажные обходы: потеря данных, фальсификация фото, ручной перенос в Excel")
bullet(s, 0.75, 4.95, 12.0, "Нет единой картины: карта, реестр, схемы и журналы живут отдельно")
bullet(s, 0.75, 5.6, 12.0, "Простои техники: аварию ищут «по памяти», а не по актуальной схеме")
box(s, 0.75, 6.45, 11.8, 0.02, fill=LINE, radius=False)
text(s, 0.75, 6.6, 11.8, 0.4, [("Итог: время и данные теряются на каждом шаге — от обхода до отчёта.", 13, True, ACCENT)])

# ---------------------------------------------------------------- 3. Решение
s = new_slide()
kicker(s, "Решение")
title(s, "Одна система: карта, реестр, схема и поле", "Цифровой двойник активов с работой онлайн и офлайн")
bullet(s, 0.75, 1.95, 6.1, "Интерактивная карта и однолинейные схемы", size=15)
bullet(s, 0.75, 2.55, 6.1, "PWA и офлайн-режим: обход без сети", size=15)
bullet(s, 0.75, 3.15, 6.1, "Фотофиксация с GPS и водяным знаком", size=15)
bullet(s, 0.75, 3.75, 6.1, "Электронный архив документов и паспортов", size=15)
bullet(s, 0.75, 4.35, 6.1, "Аудит действий и роли RBAC", size=15)
box(s, 0.75, 5.15, 5.7, 1.35, fill=CARD, line=LINE)
text(s, 0.95, 5.3, 5.3, 1.1, [
    ("«Всё, что нужно для решения — на одном экране»", 13, True, TEXT),
    ("Карта → объект → паспорт → документы → история", 10.5, False, MUTED, 6),
])
picture(s, "dashboard", 7.15, 1.85, 5.5, 4.1,
        "Дашборд: сводка по площадке, статусы и быстрые действия")

# ---------------------------------------------------------------- 4. Технологии
s = new_slide()
kicker(s, "Технологическое превосходство")
title(s, "Готово к эксплуатации, а не «ещё в разработке»")
tiles = [
    ("5 мин", "развёртывание\nв Docker", ACCENT),
    ("255+", "автотестов\nbackend", GREEN),
    ("157", "тестов\nfrontend", GREEN),
    ("2FA", "и неизменяемый\nаудит", ACCENT),
]
for i, (v, l, c) in enumerate(tiles):
    stat_card(s, 0.7 + i * 3.13, 1.95, 2.95, 1.9, v, l, c, 36)
bullet(s, 0.75, 4.25, 12.0, "CI на каждый коммит: миграции, backend, frontend, Docker-сборка", size=14.5)
bullet(s, 0.75, 4.85, 12.0, "PostgreSQL 18, FastAPI, React + TypeScript, nginx — без зарубежных SaaS", size=14.5)
bullet(s, 0.75, 5.45, 12.0, "Аддитивные миграции и слой совместимости: обновление без остановки", size=14.5)
box(s, 0.75, 6.25, 11.85, 0.02, fill=LINE, radius=False)
text(s, 0.75, 6.4, 11.85, 0.4, [("255+ и 157 — актуальные числа на момент подготовки презентации.", 10.5, False, MUTED)])

# ---------------------------------------------------------------- 5. Low-code
s = new_slide()
kicker(s, "Универсальность · Low-code")
title(s, "Не привязана к электрике", "Одна платформа для энергетиков, сантехников, КИП и других служб")
bullet(s, 0.75, 1.95, 5.9, "Модули включаются/выключаются админом", size=14.5)
bullet(s, 0.75, 2.5, 5.9, "Шаблоны контейнеров: БКРУ, гребёнки, щиты", size=14.5)
bullet(s, 0.75, 3.05, 5.9, "Любые атрибуты через конструктор полей", size=14.5)
bullet(s, 0.75, 3.6, 5.9, "Среда связей: кабель, труба, воздух, сигнал", size=14.5)
bullet(s, 0.75, 4.15, 5.9, "Цвета и состав — настраиваются без кода", size=14.5)
box(s, 0.75, 4.95, 5.7, 1.5, fill=CARD, line=LINE)
text(s, 0.95, 5.12, 5.3, 1.2, [
    ("Пример: «Гребёнка» = 1 родитель + 6 кранов", 12, True, GREEN),
    ("Создаётся в интерфейсе за минуту и сразу доступна в библиотеке схемы.", 10.5, False, MUTED, 6),
])
picture(s, "admin", 7.0, 1.85, 5.65, 4.15,
        "Админ-вкладка «Интерфейс и виджеты»: модули включаются без релиза")

# ---------------------------------------------------------------- 6. Схема
s = new_slide()
kicker(s, "Демонстрация · Однолинейная схема")
title(s, "Наглядный контроль состояния сети")
bullet(s, 0.7, 1.85, 11.9, "Красный — под напряжением · зелёный — обесточено/заземлено", size=15, dot=GREEN)
bullet(s, 0.7, 2.4, 11.9, "Ресайз блоков, перетаскивание ячеек и связи с конкретной ячейкой", size=14)
bullet(s, 0.7, 2.9, 11.9, "Автосохранение раскладки — без кнопки «Сохранить»", size=14)
picture(s, "schema", 3.35, 3.35, 6.6, 3.2,
        "Однолинейная схема: ПС 35/6 → фидеры → БКРУ-1; цвета статусов и легенда сред")

# ---------------------------------------------------------------- 7. Поле
s = new_slide()
kicker(s, "Демонстрация · Работа в поле")
title(s, "Защита от подделки данных", "Фотофиксация с датой, GPS, автором и кодом объекта")
bullet(s, 0.7, 1.95, 6.4, "Фото «до/после» с водяным знаком", size=14.5)
bullet(s, 0.7, 2.55, 6.4, "Дата, координаты, ФИО и табельный номер", size=14.5)
bullet(s, 0.7, 3.15, 6.4, "Закрытие дефекта — только с фото «после»", size=14.5)
bullet(s, 0.7, 3.75, 6.4, "Офлайн-очередь: данные уйдут при появлении сети", size=14.5)
box(s, 0.7, 4.6, 5.9, 1.4, fill=CARD, line=LINE)
text(s, 0.9, 4.76, 5.5, 1.15, [
    ("Водяной знак", 12, True, GREEN),
    ("«…56.2287, 101.8069 ±9 м · Иванов Иван Иванович · таб. 000001»", 10.5, False, MUTED, 6),
])
picture(s, "mobile", 7.15, 1.7, 3.05, 5.05,
        "Мобильные «Дефекты»: фото, автор и статус", border=LINE)
box(s, 10.45, 2.2, 2.2, 1.15, fill=CARD, line=LINE)
text(s, 10.6, 2.33, 1.95, 0.9, [("Фото", 11, True, ACCENT), ("вшито в карточку", 9.5, False, MUTED, 3)])
box(s, 10.45, 3.55, 2.2, 1.15, fill=CARD, line=LINE)
text(s, 10.6, 3.68, 1.95, 0.9, [("GPS", 11, True, ACCENT), ("координаты съёмки", 9.5, False, MUTED, 3)])
box(s, 10.45, 4.9, 2.2, 1.15, fill=CARD, line=LINE)
text(s, 10.6, 5.03, 1.95, 0.9, [("Аудит", 11, True, ACCENT), ("кто и когда", 9.5, False, MUTED, 3)])

# ---------------------------------------------------------------- 8. Экономика
s = new_slide()
kicker(s, "Экономическая эффективность")
title(s, "Эффект: время, простои и лицензии")
rows = [
    ("Обходчики", "30 мин/смену × 20 чел. = 120 ч/мес", "≈ 1,4–2,2 млн ₽/год*"),
    ("Простои техники", "быстрый поиск аварии по схеме и статусам", "меньше часов простоя"),
    ("Лицензии", "замена зарубежных аналогов", "от 3 млн ₽"),
]
x0, y0 = 0.7, 1.95
widths = [2.25, 6.35, 3.25]
for i, w in enumerate(widths):
    box(s, x0 + sum(widths[:i]), y0, w, 0.55, fill=CARD2, line=LINE, radius=False)
    labels = ["Направление", "Эффект", "Оценка"]
    text(s, x0 + sum(widths[:i]) + 0.18, y0 + 0.12, w - 0.3, 0.35, [(labels[i], 10.5, True, MUTED)])
for r, row in enumerate(rows):
    yy = y0 + 0.55 + r * 0.9
    for i, w in enumerate(widths):
        box(s, x0 + sum(widths[:i]), yy, w, 0.9, fill=CARD, line=LINE, radius=False)
        color = TEXT if i < 2 else GREEN
        size = 11.5 if i == 1 else 12.5
        bold = i == 2
        text(s, x0 + sum(widths[:i]) + 0.18, yy + 0.16, w - 0.3, 0.85,
             [(row[i], size, bold, color)], spacing=0.95)
box(s, 0.7, 5.3, 11.85, 1.1, fill=CARD2, line=ACCENT)
text(s, 0.95, 5.42, 11.3, 0.8, [
    ("Совокупный эффект: 120 ч/мес + ускорение аварийных работ + отказ от внешних лицензий", 13, True, TEXT),
    ("* Оценка при 1 000–1 500 ₽/ч; точная ставка уточняется на пилоте.", 9.5, False, MUTED, 5),
])

# ---------------------------------------------------------------- 9. План
s = new_slide()
kicker(s, "План внедрения")
title(s, "От пилота к тиражированию за 4,5 месяца")
steps = [
    ("01", "Пилот", "1 участок\n2 недели", ACCENT),
    ("02", "Карьер", "все участки\n1 месяц", ACCENT),
    ("03", "Тиражирование", "фабрика и активы\n3 месяца", GREEN),
]
for i, (num, name, term, color) in enumerate(steps):
    x = 0.7 + i * 4.05
    box(s, x, 2.0, 3.75, 2.55, fill=CARD, line=LINE)
    text(s, x + 0.25, 2.18, 1.0, 0.5, [(num, 22, True, color)])
    text(s, x + 0.25, 2.78, 3.2, 0.45, [(name, 18, True, TEXT)])
    text(s, x + 0.25, 3.35, 3.2, 0.9, [(term, 12, False, MUTED)], spacing=1.05)
    if i < 2:
        text(s, x + 3.78, 3.05, 0.4, 0.4, [("→", 22, True, ACCENT)])
bullet(s, 0.75, 5.05, 12.0, "Критерий пилота: экономия времени обходчиков ≥ 20% и 100% дефектов с фото", size=13.5)
bullet(s, 0.75, 5.65, 12.0, "После пилота — тираж без доработок ядра: модули и шаблоны настраиваются в UI", size=13.5)
box(s, 0.75, 6.4, 11.8, 0.55, fill=CARD2, line=GREEN)
text(s, 1.0, 6.5, 11.4, 0.35, [("Готовность к старту пилота — сразу после решения комитета.", 12, True, GREEN)])

# ---------------------------------------------------------------- 10. Безопасность
s = new_slide()
kicker(s, "Безопасность и соответствие")
title(s, "Данные под контролем, соответствие требованиям")
sec = [
    ("152-ФЗ", "Развёртывание на серверах в РФ,\nданные не уходят за периметр", ACCENT),
    ("RBAC", "Роли admin/operator/viewer,\nправа на каждое действие", GREEN),
    ("Аудит", "Append-only журнал:\nкто, что и когда изменил", ACCENT),
]
for i, (v, l, c) in enumerate(sec):
    x = 0.7 + i * 4.05
    box(s, x, 2.0, 3.75, 2.35, fill=CARD, line=LINE)
    text(s, x + 0.25, 2.18, 3.2, 0.6, [(v, 26, True, c)])
    text(s, x + 0.25, 2.95, 3.25, 1.2, [(l, 11.5, False, MUTED)], spacing=1.05)
bullet(s, 0.75, 4.9, 12.0, "2FA, ограничение попыток входа, CSP, защита файлов и подложки", size=14)
bullet(s, 0.75, 5.5, 12.0, "Резервное копирование, миграции с откатом, изолированные тестовые среды", size=14)
bullet(s, 0.75, 6.1, 12.0, "Все секреты — вне репозитория; в CI нет боевых данных", size=14)

# ---------------------------------------------------------------- 11. Заключение
s = new_slide()
box(s, 0, 0, W, H, fill=BG, radius=False)
box(s, 0, 0, 0.16, H, fill=GREEN, radius=False)
text(s, 0.9, 1.1, 11.5, 0.4, [("ЗАКЛЮЧЕНИЕ", 12, True, GREEN)])
text(s, 0.9, 1.75, 11.6, 1.6, [
    ("Система готова\nк работе уже сегодня", 40, True, TEXT),
], spacing=1.02)
text(s, 0.9, 3.55, 11.3, 1.15, [
    ("255+ автотестов · Docker за 5 минут · офлайн-поле · Low-code\nПодтверждено приёмками этапов 1–5 и Docker-сборкой", 16, False, MUTED),
], spacing=1.12)
box(s, 0.9, 5.05, 7.2, 1.35, fill=CARD, line=ACCENT)
text(s, 1.15, 5.22, 6.8, 1.0, [
    ("Призыв: запустить пилот на одном участке", 15, True, TEXT),
    ("2 недели · измеримые KPI · решение о тираже по факту", 11, False, MUTED, 6),
])
text(s, 0.9, 6.75, 11.5, 0.4, [("Karier GIS · Кайдзен-комитет · Декабрь 2026", 10, False, MUTED)])

prs.save(OUT)
print(f"Презентация готова! Откройте {OUT.name} в PowerPoint и сохраните как PDF")
