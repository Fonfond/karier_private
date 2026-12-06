/**
 * Заглушка «Модуль отключён» и маршрутные предохранители (этап 5).
 *
 * Прямой переход на отключённый раздел (`/cables`, `/inspections`, `/defects`,
 * `/map?view=schema`) показывает понятную заглушку с кнопкой на главную, а не
 * белый экран/ошибку. Остальные маршруты и карта работают как обычно.
 */

import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useModule, useUiModules } from '../lib/uiModules'
import { moduleEnabled } from '../lib/uiVisibility'

interface ModuleDisabledProps {
  moduleId: string
  /** Заголовок модуля, если каталог ещё не загрузился. */
  title?: string
}

export function ModuleDisabled({ moduleId, title }: ModuleDisabledProps) {
  const { items, modules } = useUiModules()
  const item = items.find((entry) => entry.id === moduleId)
  const label = title ?? item?.label ?? 'Этот раздел'
  // Если модуль успели включить в соседней вкладке — заглушки нет.
  if (moduleEnabled(modules, moduleId)) return null

  return (
    <div
      className="flex min-h-[60vh] items-center justify-center px-4 py-10"
      data-testid="module-disabled"
      data-module={moduleId}
    >
      <div className="card w-full max-w-md text-center">
        <div className="mb-2 text-[28px]" aria-hidden="true">
          🚫
        </div>
        <h2 className="text-[18px] font-semibold text-ink">Модуль отключён</h2>
        <p className="mt-2 text-[13px] leading-relaxed text-ink2">
          Раздел «{label}» выключен в настройках интерфейса площадки.
          {item?.description ? ` ${item.description}.` : ''} Включить его может администратор:
          «Типы» → «Интерфейс и виджеты».
        </p>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <Link to="/" className="btn-primary h-10 px-5 text-[13px]">
            На главную
          </Link>
          <Link to="/map" className="btn-ghost h-10 px-4 text-[13px]">
            К карте
          </Link>
        </div>
      </div>
    </div>
  )
}

/** Маршрут доступен только при включённом модуле. */
export function RequireModule({ module, children }: { module: string; children: ReactNode }) {
  const enabled = useModule(module)
  if (!enabled) return <ModuleDisabled moduleId={module} />
  return <>{children}</>
}

/**
 * `/map` открыт всегда, но режим «Схема» (`?view=schema`) — только при
 * включённом модуле `schema`. Прямой переход на схему даёт заглушку.
 */
export function RequireSchemaView({ children }: { children: ReactNode }) {
  const enabled = useModule('schema')
  const location = useLocation()
  const wantsSchema = new URLSearchParams(location.search).get('view') === 'schema'
  if (!enabled && wantsSchema) return <ModuleDisabled moduleId="schema" />
  return <>{children}</>
}
