/**
 * Модульная конфигурация интерфейса (этап 5 «Динамический UI»).
 *
 * Каталог модулей и их состояние приходят из `GET /api/ui/config` (backend
 * db_agent, миграция 0019). Провайдер грузит конфигурацию **один раз на
 * пользовательскую сессию** и кэширует её на уровне модуля: повторные монтирования
 * (StrictMode, переходы между разделами) не дёргают API.
 *
 * Ключевой принцип обратной совместимости: если конфигурацию получить не удалось
 * (нет сети, старый backend без эндпоинта, 5xx) — **все модули включены**, ровно
 * как в интерфейсе до этапа 5. Поэтому ни один раздел не «пропадает» из-за
 * сетевой ошибки.
 *
 * Сохранение (админ-вкладка «Интерфейс и виджеты») идёт через `PUT
 * /api/ui/config`; ответ API уже содержит новую resolved-конфигурацию, поэтому
 * состояние провайдера обновляется без перезагрузки страницы.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError, apiRequest } from './api'
import { useAuth } from '../auth/AuthProvider'

/** Известные модули этапа 5 (порядок = порядок переключателей в админке). */
export const UI_MODULE_IDS = [
  'lighting_masts',
  'lines',
  'cables',
  'schema',
  'inspections',
  'defects',
  'documents',
  'photos',
  'history',
] as const

export type UiModuleId = (typeof UI_MODULE_IDS)[number]

export type UiModuleKind = 'module' | 'card_tab'

export interface UiModuleItem {
  id: string
  label: string
  group: string
  kind: UiModuleKind
  description: string
  default_enabled: boolean
  enabled: boolean
  sort_order: number
}

export interface UiGroup {
  code: string
  label: string
  items: string[]
}

export interface UiSiteRef {
  id: string
  code: string
  name: string
}

export interface UiConfig {
  version: number
  catalog_version: string
  site: UiSiteRef | null
  modules: Record<string, boolean>
  items: UiModuleItem[]
  groups: UiGroup[]
  has_overrides: boolean
}

export interface UiChangedModule {
  from: boolean
  to: boolean
}

/** Ответ `PUT /api/ui/config`: та же форма конфигурации + результат сохранения. */
export interface UiConfigUpdateResult extends UiConfig {
  changed: boolean
  changed_modules: Record<string, UiChangedModule>
}

/**
 * Локальный каталог-фолбэк: нужен, если `GET /api/ui/config` недоступен.
 * Повторяет каталог backend (`app/services/ui_config.py`), чтобы админ-вкладка
 * показывала осмысленные переключатели даже при сетевой ошибке.
 */
const FALLBACK_GROUPS: UiGroup[] = [
  { code: 'modules', label: 'Модули интерфейса', items: [] },
  { code: 'asset_tabs', label: 'Вкладки карточки объекта', items: [] },
]

interface FallbackModule {
  id: string
  label: string
  group: string
  kind: UiModuleKind
  description: string
  sort_order: number
}

const FALLBACK_MODULES: FallbackModule[] = [
  {
    id: 'lighting_masts',
    label: 'Мачты освещения',
    group: 'modules',
    kind: 'module',
    description: 'Реестр мачт освещения, виджет дашборда и фильтр карты',
    sort_order: 10,
  },
  {
    id: 'lines',
    label: 'Линии',
    group: 'modules',
    kind: 'module',
    description: 'Линии электропередачи: реестр, виджеты и фильтр карты',
    sort_order: 20,
  },
  {
    id: 'cables',
    label: 'Кабели',
    group: 'modules',
    kind: 'module',
    description: 'Кабельный журнал, кабельные связи и виджеты дашборда',
    sort_order: 30,
  },
  {
    id: 'schema',
    label: 'Однолинейная схема',
    group: 'modules',
    kind: 'module',
    description: 'Схема, её редактор и переходы /map?view=schema',
    sort_order: 40,
  },
  {
    id: 'inspections',
    label: 'Обходы и осмотры',
    group: 'modules',
    kind: 'module',
    description: 'Журнал обходов, осмотров и чек-листов',
    sort_order: 50,
  },
  {
    id: 'defects',
    label: 'Дефекты',
    group: 'modules',
    kind: 'module',
    description: 'Дефекты оборудования и работы по ним',
    sort_order: 60,
  },
  {
    id: 'documents',
    label: 'Документы',
    group: 'asset_tabs',
    kind: 'card_tab',
    description: 'Вкладка «Документы» в карточке объекта',
    sort_order: 110,
  },
  {
    id: 'photos',
    label: 'Фотографии',
    group: 'asset_tabs',
    kind: 'card_tab',
    description: 'Вкладка «Фото» в карточке объекта',
    sort_order: 120,
  },
  {
    id: 'history',
    label: 'История',
    group: 'asset_tabs',
    kind: 'card_tab',
    description: 'Вкладка «История» в карточке объекта',
    sort_order: 130,
  },
]

/** Все модули включены — значение по умолчанию и аварийный фолбэк. */
export function allModulesEnabled(): Record<string, boolean> {
  return Object.fromEntries(UI_MODULE_IDS.map((id) => [id, true]))
}

function fallbackItems(): UiModuleItem[] {
  return FALLBACK_MODULES.map((module) => ({
    ...module,
    default_enabled: true,
    enabled: true,
  }))
}

function fallbackGroups(items: UiModuleItem[]): UiGroup[] {
  return FALLBACK_GROUPS.map((group) => ({
    ...group,
    items: items.filter((item) => item.group === group.code).map((item) => item.id),
  }))
}

/**
 * Нормализовать ответ API (GET или PUT) в стабильную форму.
 *
 * * отсутствующий/неизвестный модуль получает `true` (совместимость с новыми
 *   модулями каталога);
 * * `items`/`groups` при отсутствии берутся из локального каталога;
 * * `enabled` элементов всегда согласован с `modules`.
 */
export function normalizeUiConfig(raw: unknown): UiConfig {
  const data = (raw && typeof raw === 'object' ? raw : {}) as Partial<UiConfig>
  const modules = allModulesEnabled()
  if (data.modules && typeof data.modules === 'object') {
    for (const id of UI_MODULE_IDS) {
      const value = (data.modules as Record<string, unknown>)[id]
      if (typeof value === 'boolean') modules[id] = value
    }
  }

  const rawItems = Array.isArray(data.items) && data.items.length > 0 ? data.items : fallbackItems()
  const items: UiModuleItem[] = rawItems
    .filter((item) => item && typeof item.id === 'string')
    .map((item): UiModuleItem => ({
      id: item.id,
      label: typeof item.label === 'string' && item.label ? item.label : item.id,
      group: typeof item.group === 'string' && item.group ? item.group : 'modules',
      kind: item.kind === 'card_tab' ? 'card_tab' : 'module',
      description: typeof item.description === 'string' ? item.description : '',
      default_enabled: item.default_enabled !== false,
      enabled: modules[item.id] !== false,
      sort_order: Number.isFinite(item.sort_order) ? Number(item.sort_order) : 100,
    }))
    .sort((a, b) => a.sort_order - b.sort_order)

  const groups =
    Array.isArray(data.groups) && data.groups.length > 0
      ? data.groups
          .filter((group) => group && typeof group.code === 'string')
          .map((group) => ({
            code: group.code,
            label: typeof group.label === 'string' && group.label ? group.label : group.code,
            items: Array.isArray(group.items)
              ? group.items.filter((id): id is string => typeof id === 'string')
              : [],
          }))
      : fallbackGroups(items)

  return {
    version: Number.isFinite(data.version) ? Number(data.version) : 1,
    catalog_version:
      typeof data.catalog_version === 'string' && data.catalog_version
        ? data.catalog_version
        : 'fallback',
    site:
      data.site && typeof data.site === 'object' && typeof data.site.id === 'string'
        ? { id: data.site.id, code: data.site.code ?? '', name: data.site.name ?? '' }
        : null,
    modules,
    items,
    groups,
    has_overrides: data.has_overrides === true,
  }
}

/** Конфигурация по умолчанию: всё включено (в т.ч. при ошибке загрузки). */
export function defaultUiConfig(): UiConfig {
  return normalizeUiConfig(null)
}

export const uiConfigApi = {
  get: () => apiRequest<UiConfig>('/api/ui/config'),
  update: (modules: Record<string, boolean>) =>
    apiRequest<UiConfigUpdateResult>('/api/ui/config', {
      method: 'PUT',
      body: JSON.stringify({ modules }),
    }),
}

// --- кэш на сессию ---------------------------------------------------------

let cachedUserId: string | null = null
let cachedConfig: UiConfig | null = null
let pendingUserId: string | null = null
let pendingRequest: Promise<UiConfig> | null = null

/** Конфигурация, уже загруженная для этого пользователя (или null). */
export function cachedUiConfig(userId: string | null): UiConfig | null {
  if (!userId || cachedUserId !== userId) return null
  return cachedConfig
}

/** Сбросить кэш (выход из системы, тесты). */
export function resetUiConfigCache(): void {
  cachedUserId = null
  cachedConfig = null
  pendingUserId = null
  pendingRequest = null
}

function remember(userId: string, config: UiConfig): UiConfig {
  cachedUserId = userId
  cachedConfig = config
  return config
}

/**
 * Загрузить конфигурацию один раз на пользователя.
 *
 * Одновременные вызовы (StrictMode монтирует эффект дважды) разделяют один
 * HTTP-запрос. `force` игнорирует кэш — для кнопки «Обновить».
 */
export function loadUiConfig(userId: string, force = false): Promise<UiConfig> {
  const cached = cachedUiConfig(userId)
  if (cached && !force) return Promise.resolve(cached)
  if (!force && pendingRequest && pendingUserId === userId) return pendingRequest

  pendingUserId = userId
  const request = uiConfigApi
    .get()
    .then((raw) => remember(userId, normalizeUiConfig(raw)))
    .finally(() => {
      if (pendingRequest === request) {
        pendingRequest = null
        pendingUserId = null
      }
    })
  pendingRequest = request
  return request
}

/** Применить ответ PUT (или локальную конфигурацию) и обновить кэш сессии. */
export function applyUiConfig(userId: string | null, config: UiConfig): UiConfig {
  if (userId) remember(userId, config)
  return config
}

// --- контекст --------------------------------------------------------------

export interface UiModulesContextValue {
  config: UiConfig
  modules: Record<string, boolean>
  items: UiModuleItem[]
  groups: UiGroup[]
  site: UiSiteRef | null
  loading: boolean
  /** Русское описание ошибки загрузки; при ошибке действует «всё включено». */
  error: string | null
  refresh: () => Promise<void>
  saveModules: (changes: Record<string, boolean>) => Promise<UiConfigUpdateResult>
}

const UiModulesContext = createContext<UiModulesContextValue | null>(null)

export function UiModulesProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const userId = user?.id ?? null
  const [config, setConfig] = useState<UiConfig>(() => cachedUiConfig(userId) ?? defaultUiConfig())
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!userId) {
      resetUiConfigCache()
      setConfig(defaultUiConfig())
      setError(null)
      setLoading(false)
      return
    }
    const cached = cachedUiConfig(userId)
    if (cached) {
      setConfig(cached)
      setError(null)
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    loadUiConfig(userId)
      .then((next) => {
        if (cancelled) return
        setConfig(next)
        setError(null)
      })
      .catch((err) => {
        if (cancelled) return
        // Ошибка загрузки не должна «выключать» интерфейс: показываем всё.
        setConfig(defaultUiConfig())
        setError(
          err instanceof ApiError
            ? err.message
            : 'Не удалось загрузить настройки интерфейса — показаны все модули',
        )
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [userId])

  const refresh = useCallback(async () => {
    if (!userId) {
      setConfig(defaultUiConfig())
      return
    }
    setLoading(true)
    try {
      const next = await loadUiConfig(userId, true)
      setConfig(next)
      setError(null)
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'Не удалось обновить настройки интерфейса — показаны все модули',
      )
    } finally {
      setLoading(false)
    }
  }, [userId])

  const saveModules = useCallback(
    async (changes: Record<string, boolean>) => {
      const result = await uiConfigApi.update(changes)
      const next = applyUiConfig(userId, normalizeUiConfig(result))
      setConfig(next)
      setError(null)
      return result
    },
    [userId],
  )

  const value = useMemo<UiModulesContextValue>(
    () => ({
      config,
      modules: config.modules,
      items: config.items,
      groups: config.groups,
      site: config.site,
      loading,
      error,
      refresh,
      saveModules,
    }),
    [config, error, loading, refresh, saveModules],
  )

  return <UiModulesContext.Provider value={value}>{children}</UiModulesContext.Provider>
}

export function useUiModules(): UiModulesContextValue {
  const value = useContext(UiModulesContext)
  if (!value) throw new Error('useUiModules используется вне UiModulesProvider')
  return value
}

/** Включён ли модуль. Неизвестный/отсутствующий id считается включённым. */
export function useModule(id: string): boolean {
  const { modules } = useUiModules()
  return modules[id] !== false
}
