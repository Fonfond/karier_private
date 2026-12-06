/** Тесты конструктора контейнерных шаблонов (этап 4). */

import { describe, expect, it } from 'vitest'
import {
  MAX_CHILD_COUNT,
  MIN_CHILD_COUNT,
  containerPreview,
  makeChildRow,
  normalizeChildCount,
  rowsFromTemplate,
  templateJsonFromRows,
  templateKindLabel,
  validateChildRow,
  validateTemplateForm,
} from './containerTemplates'
import type { TemplateChildRow } from './containerTemplates'
import { parseCompositeTemplate } from './equipmentTemplates'

const TYPES = [
  { id: 't1', code: 'container', name: 'Контейнер', icon: '▣' },
  { id: 't2', code: 'sensor', name: 'Датчик', icon: '📟' },
  { id: 't3', code: 'valve', name: 'Клапан', icon: '🔧' },
]

function rows(...items: Array<Partial<TemplateChildRow>>): TemplateChildRow[] {
  return items.map((item) => makeChildRow(item))
}

describe('schema_block: строки → nodes', () => {
  it('количество детей = сумма количеств, роли по виду ячейки, внешние порты без voltage', () => {
    const template = templateJsonFromRows(
      'schema_block',
      rows(
        { type_code: 'sensor', count: 3, cell_kind: 'out' },
        { type_code: 'valve', count: 2, cell_kind: 'in' },
        { type_code: 'sensor', count: 1, cell_kind: 'sectional' },
      ),
      { title: 'Модуль КИП' },
    ) as Record<string, unknown>
    const nodes = template.nodes as Array<Record<string, unknown>>
    expect(nodes).toHaveLength(6)
    expect(nodes.map((node) => node.role)).toEqual([
      'outgoing', 'outgoing', 'outgoing',
      'incoming', 'incoming',
      'sectional',
    ])
    expect(nodes[0].type_code).toBe('sensor')
    expect(nodes[0].label).toBe('Отходящая 1')
    expect(nodes[3].label).toBe('Вводная 1')
    expect(template.title).toBe('Модуль КИП')
    expect(template.links).toEqual([])
    const ports = template.external_ports as Array<Record<string, unknown>>
    expect(ports.map((port) => port.code)).toEqual(['IN-1', 'OUT-1'])
    expect(ports.every((port) => !('voltage_kv' in port))).toBe(true)
  })

  it('узлы раскладываются по сетке и получают уникальные ключи', () => {
    const template = templateJsonFromRows('schema_block', rows({ type_code: 'sensor', count: 5 })) as Record<
      string,
      unknown
    >
    const nodes = template.nodes as Array<Record<string, unknown>>
    expect(new Set(nodes.map((node) => node.key)).size).toBe(5)
    expect(nodes[4]).toMatchObject({ x: 40 + 4 * 0, y: 40 + 64 })
  })

  it('обратный разбор: строки «тип + количество» восстанавливаются', () => {
    const template = templateJsonFromRows(
      'schema_block',
      rows({ type_code: 'sensor', count: 3 }, { type_code: 'valve', count: 2, cell_kind: 'in' }),
    )
    const parsed = rowsFromTemplate('schema_block', template)
    expect(parsed.editable).toBe(true)
    expect(parsed.rows.map((row) => [row.type_code, row.count, row.cell_kind])).toEqual([
      ['sensor', 3, 'out'],
      ['valve', 2, 'in'],
    ])
  })

  it('готовый блок библиотеки со связями не редактируется построчно', () => {
    const legacy = {
      nodes: [{ key: 'a', role: 'incoming', type_code: 'cell', label: 'Ввод' }],
      links: [['a', 'b']],
    }
    const parsed = rowsFromTemplate('schema_block', legacy)
    expect(parsed.editable).toBe(false)
    expect(parsed.note).toBeTruthy()
  })
})

describe('equipment: строки → v2-состав', () => {
  it('создаёт метаданные и секцию с ячейками', () => {
    const template = templateJsonFromRows(
      'equipment',
      rows(
        { type_code: 'valve', count: 2, cell_kind: 'in', label: 'Вводной клапан' },
        { type_code: 'sensor', count: 4, cell_kind: 'out' },
      ),
      { title: 'Узел КИП' },
    ) as Array<Record<string, unknown>>
    expect(template).toHaveLength(2)
    expect(template[0]).toMatchObject({ version: 2, configurable: false, cells: 6, title: 'Узел КИП' })
    const cells = template[1].cells as Array<Record<string, unknown>>
    expect(cells).toEqual([
      { cell_kind: 'in', count: 2, label: 'Вводной клапан', type_code: 'valve' },
      { cell_kind: 'out', count: 4, label: 'Отходящая', type_code: 'sensor' },
    ])
    const parsed = parseCompositeTemplate(template)
    expect(parsed.totalCells).toBe(6)
    expect(parsed.sections).toHaveLength(1)
  })

  it('без профиля состав редактируется, встроенный БКРУ — только название/иконка', () => {
    const custom = rowsFromTemplate(
      'equipment',
      templateJsonFromRows('equipment', rows({ type_code: 'sensor', count: 2 })),
    )
    expect(custom.editable).toBe(true)
    expect(custom.profile).toBeNull()

    const bkru = [
      { version: 2, profile: 'bkru', title: 'БКРУ (6 ячеек)', configurable: false, cells: 6 },
      {
        section_no: 1,
        label: 'Секция 1',
        voltage_kv: 6,
        cells: [
          { cell_kind: 'in', count: 1, label: 'Вводная' },
          { cell_kind: 'out', count: 2, label: 'Отходящая' },
          { cell_kind: 'sectional', count: 1, label: 'Секционная' },
        ],
      },
      {
        section_no: 2,
        label: 'Секция 2',
        voltage_kv: 6,
        cells: [
          { cell_kind: 'out', count: 1, label: 'Отходящая' },
          { cell_kind: 'in', count: 1, label: 'Вводная' },
        ],
      },
    ]
    const builtin = rowsFromTemplate('equipment', bkru)
    expect(builtin.editable).toBe(false)
    expect(builtin.profile).toBe('bkru')
    expect(builtin.rows.reduce((sum, row) => sum + row.count, 0)).toBe(6)
    expect(builtin.note).toBeTruthy()
  })
})

describe('валидация формы', () => {
  it('количество: целое 1…50', () => {
    expect(normalizeChildCount(1)).toBe(1)
    expect(normalizeChildCount(MAX_CHILD_COUNT)).toBe(MAX_CHILD_COUNT)
    expect(normalizeChildCount(0)).toBeNull()
    expect(normalizeChildCount(MAX_CHILD_COUNT + 1)).toBeNull()
    expect(normalizeChildCount(2.5)).toBeNull()
    expect(normalizeChildCount('abc')).toBeNull()
    expect(MIN_CHILD_COUNT).toBe(1)
  })

  it('сообщения по-русски для строки и формы', () => {
    expect(validateChildRow(makeChildRow({ type_code: '', count: 1 }))).toBe(
      'Выберите тип дочернего элемента',
    )
    expect(validateChildRow(makeChildRow({ type_code: 'sensor', count: 0 }))).toBe(
      'Количество: целое число от 1 до 50',
    )
    expect(validateChildRow(makeChildRow({ type_code: 'sensor', count: 1 }))).toBeNull()

    const errors = validateTemplateForm({ name: 'X', code: 'bad code!', parentTypeId: '', rows: [] })
    expect(errors.name).toBe('Название: минимум 2 символа')
    expect(errors.parent_type_id).toContain('Выберите родительский тип')
    expect(errors.code).toContain('Код')
    expect(errors.rows).toContain('Добавьте хотя бы один')
  })

  it('ошибка количества попадает и в общую строку, и в строку конструктора', () => {
    const row = makeChildRow({ type_code: 'sensor', count: 99 })
    const errors = validateTemplateForm({ name: 'Модуль', code: '', parentTypeId: 't1', rows: [row] })
    expect(errors.rows).toContain('Количество')
    expect(errors[`row:${row.key}`]).toContain('Количество')
  })
})

describe('предпросмотр', () => {
  it('считает дочерние объекты и подписывает родителя', () => {
    const preview = containerPreview(
      rows({ type_code: 'sensor', count: 3 }, { type_code: 'valve', count: 2, cell_kind: 'in' }),
      TYPES,
      't1',
    )
    expect(preview.children).toBe(5)
    expect(preview.items.map((item) => [item.typeName, item.count])).toEqual([
      ['Датчик', 3],
      ['Клапан', 2],
    ])
    expect(preview.summary).toBe('Родительский объект: Контейнер · 5 дочерних объектов')
    expect(preview.created).toContain('«Контейнер» + 5 дочерних объектов')
  })

  it('неизвестный тип показывается кодом, а не падает', () => {
    const preview = containerPreview(rows({ type_code: 'unknown', count: 1 }), TYPES, 't1')
    expect(preview.items[0].typeName).toBe('unknown')
    expect(preview.children).toBe(1)
  })

  it('подпись вида шаблона', () => {
    expect(templateKindLabel('schema_block')).toBe('Блок схемы')
    expect(templateKindLabel('equipment')).toBe('Состав оборудования')
  })
})
