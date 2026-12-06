/**
 * «Типы» → вкладка «Шаблоны контейнеров» (этап 4).
 *
 * CRUD универсальных шаблонов: имя, иконка, родительский тип и дочерние
 * элементы «тип + количество». Созданный блок схемы сразу появляется в
 * «Библиотеке блоков» на схеме (событие `CONTAINER_TEMPLATES_CHANGED_EVENT`),
 * а состав оборудования ставится через `/api/container-templates/{code}/instantiate`.
 * Встроенные профили БКРУ/ПС/КТП показываются корректно и не теряют состав при
 * сохранении названия/иконки.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, Badge, ConfirmDialog, Field } from '../ui'
import { ApiError } from '../../lib/api'
import type { AssetType } from '../../lib/gis'
import {
  MAX_CHILD_COUNT,
  MIN_CHILD_COUNT,
  containerPreview,
  containerTemplateApi,
  makeChildRow,
  notifyContainerTemplatesChanged,
  rowsFromTemplate,
  templateJsonFromRows,
  templateKindLabel,
  validateTemplateForm,
} from '../../lib/containerTemplates'
import type {
  ContainerTemplate,
  ContainerTemplateKind,
  ContainerTemplatePayload,
  TemplateChildRow,
} from '../../lib/containerTemplates'
import { CELL_KINDS, CELL_KIND_TITLES } from '../../lib/equipmentTemplates'
import type { CellKind } from '../../lib/equipmentTemplates'

const TEMPLATE_ICONS = [
  '▣', '🏭', '🏗', '⚡', '🔌', '🔧', '⏚', '🔁', '💡', '🧰', '📟', '🚧',
]

interface TemplateDraft {
  id: string | null
  code: string
  name: string
  icon: string
  kind: ContainerTemplateKind
  parentTypeId: string
  sort: string
  description: string
  rows: TemplateChildRow[]
  /** Состав можно править построчно (созданные шаблоны, а не встроенные профили). */
  rowsEditable: boolean
  rowsNote: string | null
  profile: string | null
}

function draftFromTemplate(template: ContainerTemplate): TemplateDraft {
  const parsed = rowsFromTemplate(template.kind, template.template_json)
  return {
    id: template.id,
    code: template.code,
    name: template.name,
    icon: template.icon ?? '▣',
    kind: template.kind,
    parentTypeId: template.parent_type_id ?? '',
    sort: String(template.sort ?? 100),
    description: template.description ?? '',
    rows: parsed.rows.length > 0 ? parsed.rows : [makeChildRow()],
    rowsEditable: parsed.editable,
    rowsNote: parsed.note,
    profile: parsed.profile,
  }
}

function newDraft(types: AssetType[]): TemplateDraft {
  const composite = types.find((type) => type.is_composite && type.is_active) ?? types.find((type) => type.is_active)
  const child = types.find((type) => type.is_active && type.code !== composite?.code)
  return {
    id: null,
    code: '',
    name: '',
    icon: '▣',
    kind: 'schema_block',
    parentTypeId: composite?.id ?? '',
    sort: '100',
    description: '',
    rows: [makeChildRow({ type_code: child?.code ?? '' })],
    rowsEditable: true,
    rowsNote: null,
    profile: null,
  }
}

function typeName(types: AssetType[], id: string | null, code: string | null): string {
  if (id) {
    const byId = types.find((type) => type.id === id)
    if (byId) return byId.name
  }
  if (code) {
    const byCode = types.find((type) => type.code === code)
    if (byCode) return byCode.name
    return code
  }
  return '—'
}

function TemplateEditor({
  draft,
  types,
  onClose,
  onSaved,
}: {
  draft: TemplateDraft
  types: AssetType[]
  onClose: () => void
  onSaved: (message: string) => void
}) {
  const [form, setForm] = useState<TemplateDraft>(draft)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const set = <K extends keyof TemplateDraft>(key: K, value: TemplateDraft[K]) =>
    setForm((prev) => ({ ...prev, [key]: value }))

  const setRow = (key: string, patch: Partial<TemplateChildRow>) =>
    setForm((prev) => ({
      ...prev,
      rows: prev.rows.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    }))

  const addRow = () => setForm((prev) => ({ ...prev, rows: [...prev.rows, makeChildRow()] }))
  const removeRow = (key: string) =>
    setForm((prev) => ({ ...prev, rows: prev.rows.filter((row) => row.key !== key) }))

  const activeTypes = useMemo(
    () => types.filter((type) => type.is_active).slice().sort((a, b) => a.name.localeCompare(b.name, 'ru')),
    [types],
  )

  const preview = useMemo(
    () => containerPreview(form.rows, types, form.parentTypeId),
    [form.parentTypeId, form.rows, types],
  )

  const save = async () => {
    const nextErrors = validateTemplateForm({
      name: form.name,
      code: form.code,
      parentTypeId: form.parentTypeId,
      rows: form.rows,
    })
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setError('Проверьте заполнение: ' + Object.values(nextErrors)[0])
      return
    }
    setBusy(true)
    setError(null)
    try {
      const payload: ContainerTemplatePayload = {
        name: form.name.trim(),
        icon: form.icon.trim() || '▣',
        kind: form.kind,
        parent_type_id: form.parentTypeId,
        sort: Number(form.sort) || 100,
        description: form.description.trim() || null,
        block_type: form.kind === 'schema_block' ? 'composite' : null,
      }
      if (form.rowsEditable) {
        payload.template_json = templateJsonFromRows(form.kind, form.rows, { title: form.name.trim() })
      }
      if (form.id) {
        await containerTemplateApi.update(form.id, payload)
        onSaved(`Шаблон «${form.name.trim()}» обновлён`)
      } else {
        const templateJson =
          payload.template_json ?? templateJsonFromRows(form.kind, form.rows, { title: form.name.trim() })
        await containerTemplateApi.create({
          ...payload,
          code: form.code.trim() || undefined,
          template_json: templateJson,
        })
        onSaved(
          form.kind === 'schema_block'
            ? `Шаблон «${form.name.trim()}» создан и доступен в «Библиотеке блоков» схемы`
            : `Состав «${form.name.trim()}» создан`,
        )
      }
      notifyContainerTemplatesChanged()
    } catch (err) {
      if (err instanceof ApiError) {
        const fields = Object.values(err.fields ?? {})
        setError(fields.length > 0 ? `${err.message} (${fields.join('; ')})` : err.message)
      } else {
        setError('Не удалось сохранить шаблон')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-testid="container-template-editor"
      className="modal-safe fixed inset-0 z-[1400] flex items-end justify-center bg-black/60 p-0 sm:items-center sm:p-4"
    >
      <div className="max-h-[calc(100dvh-var(--bottom-nav)-16px)] w-full max-w-3xl overflow-y-auto rounded-t-2xl border border-line bg-surface1 p-4 md:max-h-[92vh] sm:rounded-2xl">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-[16px] font-semibold">
            {form.id ? 'Изменить шаблон контейнера' : 'Новый шаблон контейнера'}
          </h2>
          <button type="button" className="btn-ghost h-9 px-3 text-[12px]" onClick={onClose}>
            Закрыть
          </button>
        </div>

        {error ? <Alert kind="error">{error}</Alert> : null}

        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Название">
              <input
                className="input"
                value={form.name}
                maxLength={128}
                onChange={(event) => set('name', event.target.value)}
                placeholder="Например, Модуль КИП · 4 прибора"
              />
            </Field>
            {errors.name ? <p className="mt-1 text-[11px] text-bad">{errors.name}</p> : null}
          </div>

          <Field label="Вид шаблона">
            <select
              className="input"
              value={form.kind}
              disabled={form.id !== null}
              onChange={(event) => set('kind', event.target.value as ContainerTemplateKind)}
            >
              <option value="schema_block">Блок схемы (библиотека блоков)</option>
              <option value="equipment">Состав оборудования (контейнер)</option>
            </select>
          </Field>

          <Field label="Родительский тип (объект-контейнер)">
            <select
              className="input"
              value={form.parentTypeId}
              onChange={(event) => set('parentTypeId', event.target.value)}
            >
              <option value="">— выберите тип —</option>
              {activeTypes.map((type) => (
                <option key={type.id} value={type.id}>
                  {type.icon} {type.name}
                </option>
              ))}
            </select>
          </Field>
          {errors.parent_type_id ? (
            <p className="text-[11px] text-bad sm:col-span-2">{errors.parent_type_id}</p>
          ) : null}

          <Field label="Код (необязательно)">
            <input
              className="input font-mono"
              value={form.code}
              disabled={form.id !== null}
              onChange={(event) => set('code', event.target.value)}
              placeholder="модуль_кип"
            />
          </Field>
          {errors.code ? <p className="text-[11px] text-bad">{errors.code}</p> : null}

          <Field label="Порядок сортировки">
            <input
              className="input"
              type="number"
              value={form.sort}
              onChange={(event) => set('sort', event.target.value)}
            />
          </Field>

          <Field label="Иконка">
            <div className="grid max-h-24 grid-cols-8 gap-1 overflow-y-auto rounded-lg border border-line p-1.5">
              {TEMPLATE_ICONS.map((icon) => (
                <button
                  key={icon}
                  type="button"
                  className={`grid h-7 w-7 place-items-center rounded text-[15px] ${
                    form.icon === icon ? 'bg-accent/20 ring-1 ring-accent' : 'hover:bg-surface2'
                  }`}
                  onClick={() => set('icon', icon)}
                >
                  {icon}
                </button>
              ))}
            </div>
            <input
              className="input mt-1.5"
              value={form.icon}
              maxLength={4}
              onChange={(event) => set('icon', event.target.value)}
            />
          </Field>

          <div className="sm:col-span-2">
            <Field label="Описание">
              <textarea
                className="input min-h-[56px]"
                value={form.description}
                onChange={(event) => set('description', event.target.value)}
              />
            </Field>
          </div>
        </div>

        <div className="mt-4 rounded-xl border border-line p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[13px] font-medium">Дочерние элементы</div>
              <div className="text-[11px] text-ink3">
                Тип и количество: столько детей создастся вместе с родительским объектом.
              </div>
            </div>
            {form.rowsEditable ? (
              <button type="button" className="btn-ghost h-8 px-3 text-[12px]" onClick={addRow}>
                + Добавить тип
              </button>
            ) : null}
          </div>

          {form.rowsNote ? (
            <p className="mb-2 rounded border border-line bg-surface2/60 px-2 py-1 text-[11px] text-ink3">
              {form.rowsNote}
            </p>
          ) : null}

          <div className="space-y-2">
            {form.rows.map((row, index) => (
              <div key={row.key} className="rounded-lg border border-line/70 bg-surface2/30 p-2">
                <div className="flex flex-wrap items-end gap-2">
                  <label className="min-w-[170px] flex-1">
                    <span className="label">Тип</span>
                    <select
                      className="input h-9"
                      value={row.type_code}
                      disabled={!form.rowsEditable}
                      onChange={(event) => setRow(row.key, { type_code: event.target.value })}
                    >
                      <option value="">— выберите тип —</option>
                      {activeTypes.map((type) => (
                        <option key={type.id} value={type.code}>
                          {type.icon} {type.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  {form.kind === 'equipment' ? (
                    <label className="w-[130px]">
                      <span className="label">Вид</span>
                      <select
                        className="input h-9"
                        value={row.cell_kind}
                        disabled={!form.rowsEditable}
                        onChange={(event) => setRow(row.key, { cell_kind: event.target.value as CellKind })}
                      >
                        {CELL_KINDS.map((kind) => (
                          <option key={kind} value={kind}>
                            {CELL_KIND_TITLES[kind]}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : null}
                  <label className="w-[92px]">
                    <span className="label">Кол-во</span>
                    <input
                      className="input h-9"
                      type="number"
                      min={MIN_CHILD_COUNT}
                      max={MAX_CHILD_COUNT}
                      value={row.count}
                      disabled={!form.rowsEditable}
                      onChange={(event) => setRow(row.key, { count: Number(event.target.value) })}
                    />
                  </label>
                  <label className="min-w-[130px] flex-1">
                    <span className="label">Подпись</span>
                    <input
                      className="input h-9"
                      value={row.label}
                      disabled={!form.rowsEditable}
                      placeholder={CELL_KIND_TITLES[row.cell_kind]}
                      onChange={(event) => setRow(row.key, { label: event.target.value })}
                    />
                  </label>
                  {form.rowsEditable && form.rows.length > 1 ? (
                    <button
                      type="button"
                      className="btn-ghost h-9 px-2 text-[12px] text-warm"
                      title="Убрать строку"
                      onClick={() => removeRow(row.key)}
                    >
                      ✕
                    </button>
                  ) : null}
                </div>
                {errors[`row:${row.key}`] ? (
                  <p className="mt-1 text-[11px] text-bad">{errors[`row:${row.key}`]}</p>
                ) : null}
                <span className="sr-only">строка {index + 1}</span>
              </div>
            ))}
          </div>
          {errors.rows ? <p className="mt-1 text-[11px] text-bad">{errors.rows}</p> : null}
        </div>

        <div className="mt-3 rounded-xl border border-accent/30 bg-accent/5 p-3 text-[12px]">
          <div className="mb-1 text-[11px] uppercase tracking-wide text-ink3">Предпросмотр</div>
          <div className="text-ink2">{preview.summary}</div>
          <ul className="mt-1 space-y-0.5 text-ink2">
            {preview.items.map((item) => (
              <li key={`${item.typeCode}-${item.cellKind}-${item.label}`} className="flex items-center gap-2">
                <span>{item.icon}</span>
                <span className="min-w-0 flex-1 truncate">
                  {item.typeName}
                  {form.kind === 'equipment' ? ` · ${CELL_KIND_TITLES[item.cellKind]}` : ''}
                </span>
                <span className="font-mono text-ink">×{item.count}</span>
              </li>
            ))}
          </ul>
          <div className="mt-1 text-ink3">{preview.created}</div>
          <div className="mt-1 text-ink3">
            {form.kind === 'schema_block'
              ? 'После сохранения шаблон появится в «Библиотеке блоков» на схеме: клик или drag&drop поставит его на холст.'
              : 'Ставится через «По шаблону» или API контейнерных шаблонов: родитель + дети одной транзакцией.'}
          </div>
        </div>

        <div className="mt-4 flex gap-2">
          <button type="button" className="btn-primary px-5" disabled={busy} onClick={() => void save()}>
            {busy ? 'Сохраняем…' : form.id ? 'Сохранить' : 'Создать шаблон'}
          </button>
          <button type="button" className="btn-ghost" onClick={onClose}>
            Отмена
          </button>
        </div>
      </div>
    </div>
  )
}

export function ContainerTemplatesTab({ types }: { types: AssetType[] }) {
  const [items, setItems] = useState<ContainerTemplate[]>([])
  const [includeInactive, setIncludeInactive] = useState(false)
  const [kindFilter, setKindFilter] = useState<'all' | ContainerTemplateKind>('all')
  const [draft, setDraft] = useState<TemplateDraft | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [archiving, setArchiving] = useState<ContainerTemplate | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const data = await containerTemplateApi.list({ include_inactive: true })
      setItems(data.items)
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Не удалось загрузить шаблоны контейнеров')
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const visible = items.filter((item) => {
    if (!includeInactive && !item.is_active) return false
    if (kindFilter !== 'all' && item.kind !== kindFilter) return false
    return true
  })

  const archive = async () => {
    if (!archiving) return
    setBusyId(archiving.id)
    try {
      await containerTemplateApi.remove(archiving.id)
      setNotice(`Шаблон «${archiving.name}» перемещён в архив`)
      notifyContainerTemplatesChanged()
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Не удалось архивировать шаблон')
    } finally {
      setBusyId(null)
      setArchiving(null)
    }
  }

  const restore = async (template: ContainerTemplate) => {
    setBusyId(template.id)
    try {
      await containerTemplateApi.update(template.id, { is_active: true })
      setNotice(`Шаблон «${template.name}» восстановлен`)
      notifyContainerTemplatesChanged()
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Не удалось восстановить шаблон')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-3" data-testid="container-templates-tab">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-[640px] text-[12px] text-ink2">
          Контейнер = родительский объект + дочерние элементы. Блок схемы сразу появляется в «Библиотеке блоков»;
          состав оборудования ставится по шаблону одной транзакцией.
        </p>
        <button
          type="button"
          className="btn-primary h-10 px-4 text-[13px]"
          data-testid="container-template-create"
          onClick={() => setDraft(newDraft(types))}
        >
          + Шаблон
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {(['all', 'schema_block', 'equipment'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className={`rounded-full border px-3 py-1 text-[12px] ${
              kindFilter === value ? 'border-accent bg-accent/15 text-accent' : 'border-line text-ink2'
            }`}
            onClick={() => setKindFilter(value)}
          >
            {value === 'all' ? 'Все' : templateKindLabel(value)}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-2 text-[12px] text-ink2">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(event) => setIncludeInactive(event.target.checked)}
          />
          архивные
        </label>
      </div>

      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}

      <div className="card overflow-hidden p-0">
        {visible.length === 0 ? (
          <p className="p-4 text-[13px] text-ink3">Шаблонов нет — создайте первый.</p>
        ) : (
          visible.map((template) => {
            const parentName = typeName(types, template.parent_type_id, template.parent_type_code)
            const parsedProfile = template.kind === 'equipment'
              ? rowsFromTemplate('equipment', template.template_json).profile
              : null
            return (
              <div
                key={template.id}
                className={`flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 text-[13px] ${
                  template.is_active ? '' : 'opacity-60'
                }`}
              >
                <span className="text-[16px]">{template.icon ?? '▣'}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium">{template.name}</span>
                    <span className="font-mono text-[11px] text-ink3">{template.code}</span>
                    <Badge tone="accent">{templateKindLabel(template.kind)}</Badge>
                    {parsedProfile ? <Badge tone="warm">профиль: {parsedProfile}</Badge> : null}
                    {template.has_disconnector ? <Badge tone="neutral">разъединитель</Badge> : null}
                    {!template.is_active ? <Badge tone="neutral">архив</Badge> : null}
                  </div>
                  <div className="text-[11px] text-ink3">
                    родитель: {parentName} · детей: {template.children_count}
                    {template.external_ports > 0 ? ` · внешних портов: ${template.external_ports}` : ''}
                  </div>
                </div>
                <div className="flex shrink-0 gap-1">
                  <button
                    type="button"
                    className="btn-ghost h-8 px-2 text-[12px]"
                    title="Изменить шаблон"
                    disabled={busyId === template.id}
                    onClick={() => setDraft(draftFromTemplate(template))}
                  >
                    ✎
                  </button>
                  {template.is_active ? (
                    <button
                      type="button"
                      className="btn-ghost h-8 px-2 text-[12px] text-warm"
                      title="В архив"
                      disabled={busyId === template.id}
                      onClick={() => setArchiving(template)}
                    >
                      🗑
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn-ghost h-8 px-2 text-[12px]"
                      title="Восстановить из архива"
                      disabled={busyId === template.id}
                      onClick={() => void restore(template)}
                    >
                      ↺
                    </button>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>

      <p className="text-[11px] text-ink3">
        Встроенные шаблоны БКРУ/ПС/КТП показываются с профилем; их состав не перезаписывается формой —
        можно менять название, иконку и порядок. Для произвольного состава создайте свой шаблон.
      </p>

      {draft ? (
        <TemplateEditor
          draft={draft}
          types={types}
          onClose={() => setDraft(null)}
          onSaved={async (message) => {
            setDraft(null)
            setNotice(message)
            await load()
          }}
        />
      ) : null}

      <ConfirmDialog
        open={archiving !== null}
        title="Архивировать шаблон?"
        message={
          archiving
            ? `Шаблон «${archiving.name}» скроется из библиотеки/конструктора. Его можно восстановить, включив «архивные».`
            : undefined
        }
        confirmLabel="В архив"
        busy={busyId !== null}
        onConfirm={() => void archive()}
        onCancel={() => setArchiving(null)}
      />
    </div>
  )
}
