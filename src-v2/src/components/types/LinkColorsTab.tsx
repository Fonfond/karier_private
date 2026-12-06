/**
 * «Типы» → вкладка «Цвета связей» (этап 4).
 *
 * Админ настраивает цвет каждой среды связи (`link_kind`): кабель, труба,
 * воздуховод, сигнал, прочее. Настройка применяется на схеме, карте и в
 * легендах сразу после сохранения. Дефолтные цвета заданы в `lib/linkKinds.ts`.
 */

import { useEffect, useMemo, useState } from 'react'
import { Alert, Field } from '../ui'
import {
  LINK_KINDS,
  defaultLinkKindColors,
  normalizeHexColor,
  useLinkKindColors,
} from '../../lib/linkKinds'
import type { LinkKind, LinkKindColors } from '../../lib/linkKinds'

export function LinkColorsTab() {
  const { colors, save, reset } = useLinkKindColors()
  const [draft, setDraft] = useState<LinkKindColors>(colors)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    setDraft(colors)
  }, [colors])

  const invalid = useMemo(
    () =>
      LINK_KINDS.filter((item) => normalizeHexColor(draft[item.value]) === null).map((item) => item.label),
    [draft],
  )
  const dirty = LINK_KINDS.some((item) => draft[item.value] !== colors[item.value])

  const setColor = (kind: LinkKind, value: string) =>
    setDraft((prev) => ({ ...prev, [kind]: value }))

  const apply = () => {
    const normalized = LINK_KINDS.reduce((acc, item) => {
      acc[item.value] = normalizeHexColor(draft[item.value]) ?? defaultLinkKindColors()[item.value]
      return acc
    }, {} as LinkKindColors)
    save(normalized)
    setDraft(normalized)
    setNotice('Цвета связей сохранены и применены на схеме, карте и в легендах')
  }

  const applyDefaults = () => {
    const defaults = reset()
    setDraft(defaults)
    setNotice('Возвращены дефолтные цвета связей')
  }

  return (
    <div className="space-y-3" data-testid="link-colors-tab">
      <p className="max-w-[680px] text-[12px] text-ink2">
        Цвет среды связи применяется к линиям на схеме и карте, а также к легендам.
        Пунктир по-прежнему означает разомкнутую/обесточенную связь, сплошная линия — включённую.
      </p>

      {notice ? <Alert kind="success">{notice}</Alert> : null}
      {invalid.length > 0 ? (
        <Alert kind="error">
          Проверьте цвет: {invalid.join(', ')} — нужен формат #RGB или #RRGGBB
        </Alert>
      ) : null}

      <div className="card space-y-3">
        {LINK_KINDS.map((item) => {
          const value = draft[item.value]
          const valid = normalizeHexColor(value) !== null
          return (
            <div key={item.value} className="flex flex-wrap items-end gap-3 border-b border-line/60 pb-3 last:border-0 last:pb-0">
              <div className="w-[130px]">
                <Field label={item.label}>
                  <input
                    className="input h-10 w-full"
                    type="color"
                    aria-label={`Цвет: ${item.label}`}
                    value={valid ? normalizeHexColor(value) ?? item.color : item.color}
                    onChange={(event) => setColor(item.value, event.target.value)}
                  />
                </Field>
              </div>
              <label className="w-[120px]">
                <span className="label">HEX</span>
                <input
                  className={`input h-10 font-mono ${valid ? '' : 'border-bad'}`}
                  value={value}
                  maxLength={7}
                  onChange={(event) => setColor(item.value, event.target.value)}
                />
              </label>
              <div className="flex-1">
                <div className="label">Предпросмотр</div>
                <div className="flex items-center gap-2 rounded-lg border border-line bg-surface2/40 px-3 py-2">
                  <span
                    className="inline-block h-[3px] w-16 rounded-full"
                    style={{ background: valid ? value : item.color }}
                  />
                  <span className="text-[12px] text-ink2">связь · {item.short}</span>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary h-10 px-4 text-[13px]" disabled={invalid.length > 0} onClick={apply}>
          Сохранить цвета
        </button>
        <button type="button" className="btn-ghost h-10 px-3 text-[13px]" onClick={applyDefaults}>
          Вернуть дефолтные
        </button>
        {dirty ? <span className="self-center text-[11px] text-warm">есть несохранённые изменения</span> : null}
      </div>

      <p className="text-[11px] text-ink3">
        Настройка хранится в браузере администратора (как режим презентации и видимость рамки схемы):
        в API этапа 4 нет endpoint'а настроек интерфейса. Дефолты заданы в коде и совпадают на всех устройствах.
      </p>
    </div>
  )
}
