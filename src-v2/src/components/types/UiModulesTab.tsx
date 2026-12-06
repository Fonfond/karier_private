/**
 * Админ-вкладка «Интерфейс и виджеты» (этап 5).
 *
 * Показывает каталог модулей из `GET /api/ui/config` двумя группами
 * («Модули интерфейса» и «Вкладки карточки объекта»), позволяет включить/
 * выключить каждый модуль и сохранить частичным `PUT /api/ui/config`.
 * После ответа провайдер обновляет feature-flags — меню, дашборд, карта и
 * карточка объекта меняются сразу, без перезагрузки.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, Badge } from '../ui'
import { ApiError } from '../../lib/api'
import { useUiModules } from '../../lib/uiModules'
import type { UiModuleItem } from '../../lib/uiModules'

function Toggle({
  checked,
  disabled,
  label,
  onChange,
  testId,
}: {
  checked: boolean
  disabled?: boolean
  label: string
  onChange: (next: boolean) => void
  testId: string
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      data-testid={testId}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition ${
        checked ? 'border-accent bg-accent' : 'border-line bg-surface2'
      } ${disabled ? 'cursor-not-allowed opacity-50' : ''}`}
    >
      <span
        className={`inline-block h-4 w-4 transform rounded-full bg-[#08131F] transition ${
          checked ? 'translate-x-6' : 'translate-x-1'
        }`}
      />
    </button>
  )
}

export function UiModulesTab() {
  const { items, groups, site, modules, loading, error, saveModules, refresh } = useUiModules()
  const [draft, setDraft] = useState<Record<string, boolean>>(() => ({ ...modules }))
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)

  // Любое обновление конфигурации (загрузка, сохранение, соседняя вкладка)
  // синхронизирует черновик — переключатели всегда показывают актуальное.
  useEffect(() => {
    setDraft({ ...modules })
  }, [modules])

  const changes = useMemo(() => {
    const result: Record<string, boolean> = {}
    for (const item of items) {
      if (draft[item.id] !== undefined && draft[item.id] !== modules[item.id]) {
        result[item.id] = draft[item.id]
      }
    }
    return result
  }, [draft, items, modules])

  const changedCount = Object.keys(changes).length

  const setModule = (id: string, next: boolean) => {
    setNotice(null)
    setDraft((prev) => ({ ...prev, [id]: next }))
  }

  const save = useCallback(async () => {
    if (changedCount === 0) return
    setSaving(true)
    setSaveError(null)
    setNotice(null)
    try {
      const result = await saveModules(changes)
      const count = Object.keys(result.changed_modules ?? {}).length
      setNotice(
        result.changed && count > 0
          ? `Сохранено: ${count} ${count === 1 ? 'модуль' : count < 5 ? 'модуля' : 'модулей'}. Интерфейс обновлён.`
          : 'Конфигурация не изменилась',
      )
    } catch (err) {
      setSaveError(
        err instanceof ApiError ? err.message : 'Не удалось сохранить настройки интерфейса',
      )
    } finally {
      setSaving(false)
    }
  }, [changedCount, changes, saveModules])

  const itemById = useMemo(() => {
    const map = new Map<string, UiModuleItem>()
    for (const item of items) map.set(item.id, item)
    return map
  }, [items])

  const renderRow = (item: UiModuleItem) => {
    const checked = draft[item.id] ?? item.enabled
    return (
      <div
        key={item.id}
        className="flex items-start gap-3 border-b border-line px-3 py-3 last:border-b-0"
        data-testid={`ui-module-row-${item.id}`}
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[14px] font-medium text-ink">{item.label}</span>
            <span className="font-mono text-[11px] text-ink3">{item.id}</span>
            {checked ? <Badge tone="ok">включён</Badge> : <Badge tone="neutral">выключен</Badge>}
          </div>
          {item.description ? (
            <p className="mt-0.5 text-[12px] leading-relaxed text-ink2">{item.description}</p>
          ) : null}
        </div>
        <Toggle
          checked={checked}
          disabled={saving}
          label={`Модуль «${item.label}»`}
          testId={`ui-module-toggle-${item.id}`}
          onChange={(next) => setModule(item.id, next)}
        />
      </div>
    )
  }

  return (
    <div className="space-y-3" data-testid="ui-modules-tab">
      <div className="card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold">Интерфейс и виджеты</h2>
            <p className="mt-1 max-w-2xl text-[12px] leading-relaxed text-ink2">
              Включайте только то, что использует площадка: выключенные модули исчезают из меню,
              дашборда, фильтров карты и карточки объекта, а прямой переход на их страницу
              показывает заглушку «Модуль отключён». По умолчанию включены все модули — старый
              интерфейс работает без изменений.
            </p>
            <p className="mt-1 text-[12px] text-ink3">
              Площадка: <span className="text-ink">{site ? site.name : 'по умолчанию'}</span>
              {site ? <span className="font-mono"> · {site.code}</span> : null} · изменения
              применяются ко всем пользователям после сохранения
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-ghost h-9 px-3 text-[12px]"
              disabled={loading || saving}
              onClick={() => void refresh()}
            >
              {loading ? 'Обновляем…' : 'Обновить'}
            </button>
            <button
              type="button"
              className="btn-ghost h-9 px-3 text-[12px]"
              disabled={changedCount === 0 || saving}
              onClick={() => {
                setDraft({ ...modules })
                setNotice(null)
                setSaveError(null)
              }}
            >
              Сбросить
            </button>
            <button
              type="button"
              className="btn-primary h-9 px-4 text-[12px]"
              disabled={changedCount === 0 || saving}
              onClick={() => void save()}
            >
              {saving ? 'Сохраняем…' : changedCount > 0 ? `Сохранить (${changedCount})` : 'Сохранить'}
            </button>
          </div>
        </div>

        {error ? (
          <div className="mt-3">
            <Alert kind="info">
              {error}. Показаны значения по умолчанию — все модули включены; попробуйте «Обновить».
            </Alert>
          </div>
        ) : null}
        {saveError ? (
          <div className="mt-3">
            <Alert kind="error">{saveError}</Alert>
          </div>
        ) : null}
        {notice ? (
          <div className="mt-3">
            <Alert kind="success">{notice}</Alert>
          </div>
        ) : null}
      </div>

      {groups.map((group) => {
        const groupItems = group.items
          .map((id) => itemById.get(id))
          .filter((item): item is UiModuleItem => Boolean(item))
        const fallback = groupItems.length
          ? groupItems
          : items.filter((item) => item.group === group.code)
        if (fallback.length === 0) return null
        return (
          <section key={group.code} className="card overflow-hidden p-0" data-testid={`ui-group-${group.code}`}>
            <div className="border-b border-line bg-surface2/40 px-3 py-2 text-[12px] font-medium uppercase tracking-wide text-ink3">
              {group.label}
            </div>
            {fallback.map(renderRow)}
          </section>
        )
      })}

      <p className="text-[11px] leading-relaxed text-ink3">
        Выключение модуля не удаляет данные: объекты, кабели, обходы и документы остаются в БД и
        снова появятся в интерфейсе после включения. Сохранение пишется в журнал аудита
        (<span className="font-mono">ui.config_updated</span>).
      </p>
    </div>
  )
}
