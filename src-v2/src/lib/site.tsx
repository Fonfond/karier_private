/**
 * Площадка (этап 4 «Универсализация ядра»).
 *
 * Раньше отраслевое название было зашито в шапку, дашборд, карту и подписи —
 * теперь название и тип площадки приходят из API (`GET /api/site`, поля
 * `name`/`site_type`). Компоненты берут подпись через `useSite()`; админ может
 * изменить название и тип (участок/завод/цех/подстанция) в «Типах» → вкладка
 * «Площадка».
 *
 * `quarry` остаётся значением по умолчанию для старых данных (совместимость с
 * БКРУ-6 и существующей базой), но в интерфейсе он показывается нейтральным
 * словом «Площадка», а не отраслевым названием.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError, apiRequest } from './api'

export type SiteKind = 'quarry' | 'plant' | 'shop' | 'substation' | 'other'

export interface SiteOut {
  id: string
  code: string
  name: string
  site_type: SiteKind
  timezone: string
  crs_name: string
  is_active: boolean
}

export interface SiteTypeOption {
  value: SiteKind
  /** Слово для бейджа/заголовка. */
  label: string
  /** Предложный падеж: «Сводка по площадке/заводу/цеху/подстанции». */
  prepositional: string
  icon: string
}

export const SITE_TYPE_OPTIONS: readonly SiteTypeOption[] = [
  { value: 'quarry', label: 'Площадка', prepositional: 'площадке', icon: '🏗' },
  { value: 'plant', label: 'Завод', prepositional: 'заводу', icon: '🏭' },
  { value: 'shop', label: 'Цех', prepositional: 'цеху', icon: '🏢' },
  { value: 'substation', label: 'Подстанция', prepositional: 'подстанции', icon: '⚡' },
  { value: 'other', label: 'Площадка', prepositional: 'площадке', icon: '📍' },
]

const SITE_TYPE_BY_VALUE = new Map<string, SiteTypeOption>(
  SITE_TYPE_OPTIONS.map((option) => [option.value, option]),
)

/** Нейтральное слово для типа площадки (Площадка/Завод/Цех/Подстанция). */
export function siteTypeLabel(kind: string | null | undefined): string {
  return SITE_TYPE_BY_VALUE.get(String(kind ?? ''))?.label ?? 'Площадка'
}

/** Предложный падеж для фраз вида «Сводка по …». */
export function siteTypePrepositional(kind: string | null | undefined): string {
  return SITE_TYPE_BY_VALUE.get(String(kind ?? ''))?.prepositional ?? 'площадке'
}

export function siteTypeIcon(kind: string | null | undefined): string {
  return SITE_TYPE_BY_VALUE.get(String(kind ?? ''))?.icon ?? '📍'
}

/** Название площадки для шапки/заголовков: из API, иначе нейтральное слово. */
export function siteTitle(site: SiteOut | null | undefined): string {
  const name = site?.name?.trim()
  return name ? name : 'Площадка'
}

/** «Площадка «Западный №1»» — тип + название для подзаголовков. */
export function siteCaption(site: SiteOut | null | undefined): string {
  const kind = siteTypeLabel(site?.site_type)
  const name = site?.name?.trim()
  return name ? `${kind} «${name}»` : kind
}

export const siteApi = {
  /** Текущая активная площадка. */
  get: () => apiRequest<SiteOut>('/api/site'),

  list: (params: { include_inactive?: boolean } = {}) =>
    apiRequest<{ items: SiteOut[]; total: number }>(
      `/api/sites${params.include_inactive ? '?include_inactive=true' : ''}`,
    ),

  /** Правка площадки (админ): название, тип, часовой пояс, СК. */
  update: (payload: Partial<Pick<SiteOut, 'name' | 'site_type' | 'timezone' | 'crs_name' | 'is_active'>>) =>
    apiRequest<SiteOut>('/api/site', { method: 'PATCH', body: JSON.stringify(payload) }),
}

export interface SiteContextValue {
  site: SiteOut | null
  loading: boolean
  error: string | null
  /** Перечитать площадку с сервера. */
  refresh: () => Promise<void>
  /** Применить ответ `PATCH /api/site` без повторного запроса. */
  applySite: (site: SiteOut) => void
}

const SiteContext = createContext<SiteContextValue | null>(null)

export function SiteProvider({ children }: { children: ReactNode }) {
  const [site, setSite] = useState<SiteOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      setSite(await siteApi.get())
      setError(null)
    } catch (err) {
      // 401 обрабатывает AuthProvider; для остальных ошибок интерфейс живёт
      // на нейтральном слове «Площадка» и не роняет шапку/дашборд.
      setError(err instanceof ApiError ? err.message : 'Не удалось загрузить площадку')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const applySite = useCallback((next: SiteOut) => {
    setSite(next)
    setError(null)
  }, [])

  const value = useMemo<SiteContextValue>(
    () => ({ site, loading, error, refresh, applySite }),
    [applySite, error, loading, refresh, site],
  )

  return <SiteContext.Provider value={value}>{children}</SiteContext.Provider>
}

export function useSite(): SiteContextValue {
  const value = useContext(SiteContext)
  if (value === null) {
    throw new Error('useSite используется вне SiteProvider')
  }
  return value
}
