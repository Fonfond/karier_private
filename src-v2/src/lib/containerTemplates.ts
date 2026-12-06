/**
 * Конструктор контейнерных шаблонов (этап 4).
 *
 * Один шаблон описывает «родительский объект + дочерние элементы»:
 * `kind='schema_block'` — блок схемы (появляется в «Библиотеке блоков» и
 * ставится на холст через `POST /api/schema/blocks/{code}/instantiate`),
 * `kind='equipment'` — состав комплектного оборудования (БКРУ/ПС/КТП и любые
 * универсальные контейнеры, `POST /api/container-templates/{code}/instantiate`).
 *
 * UI редактирует строки «тип + количество», а здесь они превращаются в
 * `template_json` того формата, который уже понимает backend:
 *  - блок схемы: `{nodes, links, external_ports}` (узел = дочерний объект);
 *  - оборудование: v2-массив `[мета, секция{cells}]` (cell = дочерняя ячейка).
 * Обратное преобразование нужно, чтобы админ мог править созданный шаблон.
 */

import { apiRequest } from './api'
import { CELL_KIND_TITLES, CELL_KIND_BY_ROLE, parseCompositeTemplate, pluralRu } from './equipmentTemplates'
import type { CellKind } from './equipmentTemplates'

export type ContainerTemplateKind = 'schema_block' | 'equipment'
export type ContainerBlockType = 'composite' | 'simple'

/** Минимум/максимум детей в одной строке конструктора (как в API: 1…50). */
export const MIN_CHILD_COUNT = 1
export const MAX_CHILD_COUNT = 50

export interface ContainerTemplate {
  id: string
  code: string
  name: string
  icon: string | null
  kind: ContainerTemplateKind
  block_type: ContainerBlockType | null
  parent_type_id: string | null
  parent_type_code: string | null
  template_json: Record<string, unknown> | unknown[]
  is_active: boolean
  sort: number
  children_count: number
  external_ports: number
  roles: string[]
  has_disconnector: boolean
  description: string | null
  created_at: string
  updated_at: string
}

export interface ContainerTemplatePayload {
  code?: string
  name: string
  icon?: string
  kind: ContainerTemplateKind
  block_type?: ContainerBlockType | null
  parent_type_id?: string | null
  /** При правке встроенного профиля поле не отправляется (состав сохраняется). */
  template_json?: Record<string, unknown> | unknown[]
  is_active?: boolean
  sort?: number
  description?: string | null
}

/** Создание: состав обязателен — иначе backend отклонит пустой шаблон. */
export type ContainerTemplateCreatePayload = ContainerTemplatePayload & {
  template_json: Record<string, unknown> | unknown[]
}

export interface ContainerInstantiateResult {
  asset_id: string
  code: string
  name: string
  template_code: string
  kind: string
  parent_type_code: string | null
  children: number
  child_ids: string[]
  disconnector_id: string | null
}

/** Событие «шаблоны изменились»: библиотека блоков на схеме перечитывает список. */
export const CONTAINER_TEMPLATES_CHANGED_EVENT = 'karier:container-templates-changed'

export function notifyContainerTemplatesChanged(): void {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(CONTAINER_TEMPLATES_CHANGED_EVENT))
  }
}

export const containerTemplateApi = {
  list: (params: { include_inactive?: boolean; kind?: ContainerTemplateKind } = {}) => {
    const query = new URLSearchParams()
    if (params.include_inactive) query.set('include_inactive', 'true')
    if (params.kind) query.set('kind', params.kind)
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return apiRequest<{ items: ContainerTemplate[]; total: number }>(`/api/container-templates${suffix}`)
  },

  get: (code: string) => apiRequest<ContainerTemplate>(`/api/container-templates/${encodeURIComponent(code)}`),

  create: (payload: ContainerTemplateCreatePayload) =>
    apiRequest<ContainerTemplate>('/api/container-templates', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  update: (id: string, payload: Partial<ContainerTemplatePayload>) =>
    apiRequest<ContainerTemplate>(`/api/container-templates/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  /** Мягкое удаление: шаблон уходит в архив (`is_active=false`). */
  remove: (id: string) =>
    apiRequest<ContainerTemplate>(`/api/container-templates/${id}`, { method: 'DELETE' }),

  /** Проверить состав без сохранения (используется конструктором). */
  validate: (payload: { kind: ContainerTemplateKind; code?: string | null; template_json: unknown }) =>
    apiRequest<{ valid: boolean; kind: string }>('/api/container-templates/validate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  instantiate: (
    code: string,
    payload: { x: number; y: number; name?: string; cells_per_section?: number | null },
  ) =>
    apiRequest<ContainerInstantiateResult>(
      `/api/container-templates/${encodeURIComponent(code)}/instantiate`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
}

// --- строки конструктора -----------------------------------------------------

export interface TemplateChildRow {
  key: string
  type_code: string
  count: number
  cell_kind: CellKind
  label: string
}

let rowSeq = 0
export function nextRowKey(): string {
  rowSeq += 1
  return `row-${rowSeq}`
}

export function makeChildRow(partial: Partial<TemplateChildRow> = {}): TemplateChildRow {
  return {
    key: partial.key ?? nextRowKey(),
    type_code: partial.type_code ?? '',
    count: partial.count ?? 1,
    cell_kind: partial.cell_kind ?? 'out',
    label: partial.label ?? '',
  }
}

/** Роль элемента схемы по виду ячейки (backend ждёт `role` в узле блока). */
export const SCHEMA_ROLE_BY_CELL_KIND: Record<CellKind, string> = {
  in: 'incoming',
  out: 'outgoing',
  sectional: 'sectional',
}

export function cellKindLabel(kind: CellKind): string {
  const title = CELL_KIND_TITLES[kind] ?? 'элемент'
  return title.charAt(0).toUpperCase() + title.slice(1)
}

/** Количество: целое 1…50 (иначе `null` — ошибка валидации). */
export function normalizeChildCount(value: unknown): number | null {
  const parsed = Number(value)
  if (!Number.isInteger(parsed)) return null
  if (parsed < MIN_CHILD_COUNT || parsed > MAX_CHILD_COUNT) return null
  return parsed
}

/** Проверка строки конструктора: сообщение по-русски или `null`. */
export function validateChildRow(row: TemplateChildRow): string | null {
  if (!row.type_code.trim()) return 'Выберите тип дочернего элемента'
  if (normalizeChildCount(row.count) === null) {
    return `Количество: целое число от ${MIN_CHILD_COUNT} до ${MAX_CHILD_COUNT}`
  }
  return null
}

/** Проверка всей формы конструктора: `{field: сообщение}`. */
export interface TemplateFormInput {
  name: string
  code: string
  parentTypeId: string
  rows: TemplateChildRow[]
}

export function validateTemplateForm(form: TemplateFormInput): Record<string, string> {
  const errors: Record<string, string> = {}
  if (form.name.trim().length < 2) errors.name = 'Название: минимум 2 символа'
  if (form.name.trim().length > 128) errors.name = 'Название: не больше 128 символов'
  if (!form.parentTypeId) errors.parent_type_id = 'Выберите родительский тип (объект-контейнер)'
  if (form.code.trim() && !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(form.code.trim().toLowerCase())) {
    errors.code = 'Код: латиница, цифры, дефис и подчёркивание'
  }
  if (form.rows.length === 0) errors.rows = 'Добавьте хотя бы один дочерний элемент'
  const rowErrors: Record<string, string> = {}
  form.rows.forEach((row) => {
    const message = validateChildRow(row)
    if (message) rowErrors[row.key] = message
  })
  if (Object.keys(rowErrors).length > 0) {
    errors.rows = Object.values(rowErrors)[0]
    Object.entries(rowErrors).forEach(([key, message]) => {
      errors[`row:${key}`] = message
    })
  }
  const total = form.rows.reduce((sum, row) => sum + (Number(row.count) || 0), 0)
  if (total > MAX_CHILD_COUNT * 5) errors.rows = 'Слишком много дочерних элементов в одном шаблоне'
  return errors
}

/** Строка-подпись элемента: «Отходящая», «Вводная», … с номером при повторе. */
function nodeLabel(row: TemplateChildRow, index: number, total: number): string {
  const base = row.label.trim() || cellKindLabel(row.cell_kind)
  return total > 1 ? `${base} ${index + 1}` : base
}

/**
 * `template_json` из строк конструктора.
 * `title` попадает в метаданные — по нему мастер «По шаблону» показывает состав.
 */
export function templateJsonFromRows(
  kind: ContainerTemplateKind,
  rows: TemplateChildRow[],
  options: { title?: string } = {},
): Record<string, unknown> | unknown[] {
  const title = options.title?.trim() || undefined

  if (kind === 'schema_block') {
    const nodes: Array<Record<string, unknown>> = []
    let number = 0
    for (const row of rows) {
      const count = normalizeChildCount(row.count) ?? 0
      for (let index = 0; index < count; index += 1) {
        const position = number
        number += 1
        nodes.push({
          key: `c${number}`,
          role: SCHEMA_ROLE_BY_CELL_KIND[row.cell_kind],
          label: nodeLabel(row, index, count),
          type_code: row.type_code,
          x: 40 + (position % 4) * 150,
          y: 40 + Math.floor(position / 4) * 64,
          params: {},
        })
      }
    }
    const template: Record<string, unknown> = {
      version: 2,
      nodes,
      links: [],
      external_ports: [
        { code: 'IN-1', kind: 'in', label: 'Ввод' },
        { code: 'OUT-1', kind: 'out', label: 'Выход' },
      ],
    }
    if (title) template.title = title
    return template
  }

  const cells = rows.map((row) => ({
    cell_kind: row.cell_kind,
    count: normalizeChildCount(row.count) ?? 1,
    label: row.label.trim() || cellKindLabel(row.cell_kind),
    type_code: row.type_code,
  }))
  const total = cells.reduce((sum, cell) => sum + cell.count, 0)
  const meta: Record<string, unknown> = {
    version: 2,
    configurable: false,
    cells: total,
  }
  if (title) meta.title = title
  return [meta, { version: 2, section_no: 1, label: 'Состав', cells }]
}

export interface ParsedTemplateRows {
  rows: TemplateChildRow[]
  /** Можно ли править состав построчно (созданные в конструкторе шаблоны). */
  editable: boolean
  /** Пояснение, почему состав только для чтения. */
  note: string | null
  /** Профиль встроенного оборудования (bkru/ps_35_6/ktp) — электрические подписи. */
  profile: string | null
}

/** Разобрать `template_json` обратно в строки «тип + количество». */
export function rowsFromTemplate(
  kind: ContainerTemplateKind,
  template: unknown,
): ParsedTemplateRows {
  if (kind === 'equipment') {
    const parsed = parseCompositeTemplate(template)
    const rows: TemplateChildRow[] = []
    const seen = new Map<string, TemplateChildRow>()
    for (const section of parsed.sections) {
      for (const cell of section.cells) {
        const typeCode = cell.type_code ?? ''
        const key = `${typeCode}|${cell.cell_kind}|${cell.label}`
        const existing = seen.get(key)
        if (existing) {
          existing.count += cell.count
          continue
        }
        const row = makeChildRow({
          type_code: typeCode,
          count: cell.count,
          cell_kind: cell.cell_kind,
          label: cell.label,
        })
        seen.set(key, row)
        rows.push(row)
      }
    }
    if (parsed.disconnector) {
      rows.push(
        makeChildRow({
          type_code: parsed.disconnector.type_code ?? '',
          count: 1,
          cell_kind: parsed.disconnector.cell_kind,
          label: parsed.disconnector.label,
        }),
      )
    }
    const profile = parsed.profile
    const builtin = profile != null
    return {
      rows,
      editable: !builtin,
      note: builtin
        ? 'Встроенный состав профиля (БКРУ/ПС/КТП): количество и типы ячеек задаёт профиль. Здесь можно изменить название и иконку, а для своего состава создайте новый шаблон.'
        : null,
      profile,
    }
  }

  const dict = template && typeof template === 'object' && !Array.isArray(template)
    ? (template as Record<string, unknown>)
    : {}
  const nodes = Array.isArray(dict.nodes) ? dict.nodes : []
  const links = Array.isArray(dict.links) ? dict.links : []
  const rows: TemplateChildRow[] = []
  const seen = new Map<string, TemplateChildRow>()
  let hasCustomParams = false
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue
    const entry = node as Record<string, unknown>
    const params = entry.params
    if (params && typeof params === 'object' && Object.keys(params as Record<string, unknown>).length > 0) {
      hasCustomParams = true
    }
    const role = String(entry.role ?? '').toLowerCase()
    const cellKind: CellKind = CELL_KIND_BY_ROLE[role] ?? 'out'
    const typeCode = String(entry.type_code ?? '')
    const key = `${typeCode}|${cellKind}`
    const existing = seen.get(key)
    if (existing) {
      existing.count += 1
      continue
    }
    const row = makeChildRow({
      type_code: typeCode,
      count: 1,
      cell_kind: cellKind,
      label: String(entry.label ?? ''),
    })
    seen.set(key, row)
    rows.push(row)
  }
  const editable = nodes.length > 0 && links.length === 0 && !hasCustomParams
  return {
    rows,
    editable,
    note: editable
      ? null
      : 'Это готовый блок библиотеки (связи/параметры узлов): состав не разбирается на строки. Название и иконку менять можно.',
    profile: null,
  }
}

// --- предпросмотр ------------------------------------------------------------

export interface ContainerPreviewItem {
  typeCode: string
  typeName: string
  icon: string
  count: number
  cellKind: CellKind
  label: string
}

export interface ContainerPreview {
  items: ContainerPreviewItem[]
  children: number
  /** «Родительский объект + N дочерних объектов». */
  summary: string
  /** Строка «Будет создано: …» для формы. */
  created: string
}

interface PreviewType {
  id?: string
  code: string
  name: string
  icon?: string | null
}

/** Предпросмотр: ровно то, что создаст backend при установке шаблона. */
export function containerPreview(
  rows: TemplateChildRow[],
  types: PreviewType[],
  parentTypeId: string | null | undefined,
): ContainerPreview {
  const byCode = new Map(types.map((type) => [type.code, type]))
  const items: ContainerPreviewItem[] = rows.map((row) => {
    const type = byCode.get(row.type_code)
    return {
      typeCode: row.type_code,
      typeName: type?.name ?? (row.type_code || 'тип не выбран'),
      icon: type?.icon ?? '▣',
      count: Number(row.count) || 0,
      cellKind: row.cell_kind,
      label: row.label.trim() || cellKindLabel(row.cell_kind),
    }
  })
  const children = items.reduce((sum, item) => sum + item.count, 0)
  const parent = types.find((type) => type.id === parentTypeId || type.code === parentTypeId)
  const parentName = parent?.name ?? 'родительский объект'
  return {
    items,
    children,
    summary: `Родительский объект: ${parentName} · ${children} ${pluralRu(children, ['дочерний объект', 'дочерних объекта', 'дочерних объектов'])}`,
    created: `Будет создано: «${parentName}» + ${children} ${pluralRu(children, ['дочерний объект', 'дочерних объекта', 'дочерних объектов'])}`,
  }
}

/** Подпись вида шаблона в списке. */
export function templateKindLabel(kind: ContainerTemplateKind): string {
  return kind === 'schema_block' ? 'Блок схемы' : 'Состав оборудования'
}
