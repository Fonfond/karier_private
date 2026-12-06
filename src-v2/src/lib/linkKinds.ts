/**
 * Универсальные виды связей и их цвета (этап 4).
 *
 * `gis.links.link_kind` — среда связи: кабель / труба / воздуховод / сигнал /
 * прочее. Цвет каждой среды настраивает админ (вкладка «Цвета связей» в
 * «Типах»); настройка применяется на схеме, карте и в легендах без перезагрузки.
 *
 * Настройка живёт в браузере (localStorage): в API этапа 4 нет endpoint'а
 * настроек интерфейса, а `link_kind` — данные связи. Дефолтные цвета заданы в
 * коде, поэтому на новом устройстве интерфейс сразу выглядит единообразно.
 */

import { useCallback, useEffect, useState } from 'react'

export type LinkKind = 'cable' | 'pipe' | 'air' | 'signal' | 'other'

export interface LinkKindMeta {
  value: LinkKind
  /** Подпись в интерфейсе. */
  label: string
  /** Короткая подпись для легенды/фильтров. */
  short: string
  /** Дефолтный цвет (электрический кабель — акцентный синий). */
  color: string
  icon: string
}

export const LINK_KINDS: readonly LinkKindMeta[] = [
  { value: 'cable', label: 'Кабель', short: 'кабель', color: '#4C9AFF', icon: '〰' },
  { value: 'pipe', label: 'Труба', short: 'труба', color: '#22C55E', icon: '═' },
  { value: 'air', label: 'Воздуховод', short: 'воздуховод', color: '#C4A1FF', icon: '≋' },
  { value: 'signal', label: 'Сигнал', short: 'сигнал', color: '#F5A524', icon: '⌁' },
  { value: 'other', label: 'Прочее', short: 'прочее', color: '#9FB0C0', icon: '┄' },
]

export const LINK_KINDS_STORAGE_KEY = 'karier-link-kind-colors'
/** Событие «настройка цветов изменилась» — слушают схема, карта и легенды. */
export const LINK_COLORS_CHANGED_EVENT = 'karier:link-kind-colors-changed'

const LINK_KIND_VALUES = LINK_KINDS.map((item) => item.value)

export type LinkKindColors = Record<LinkKind, string>

export function isLinkKind(value: unknown): value is LinkKind {
  return typeof value === 'string' && (LINK_KIND_VALUES as readonly string[]).includes(value)
}

/** Дефолтные цвета всех видов связей (копия, чтобы вызывающий не менял константу). */
export function defaultLinkKindColors(): LinkKindColors {
  return LINK_KINDS.reduce((acc, item) => {
    acc[item.value] = item.color
    return acc
  }, {} as LinkKindColors)
}

/** Проверка hex-цвета `#RGB` / `#RRGGBB`; возвращает нормализованный `#RRGGBB`. */
export function normalizeHexColor(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const raw = value.trim()
  const match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(raw)
  if (!match) return null
  const hex = match[1]
  if (hex.length === 3) {
    return `#${hex[0]}${hex[0]}${hex[1]}${hex[1]}${hex[2]}${hex[2]}`.toUpperCase()
  }
  return `#${hex.toUpperCase()}`
}

function storageOrNull(explicit?: Storage | null): Storage | null {
  if (explicit !== undefined) return explicit
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/**
 * Прочитать настройку: дефолты + сохранённые валидные значения.
 * Битые/неизвестные ключи игнорируются — интерфейс не остаётся без цвета.
 */
export function readLinkKindColors(storage?: Storage | null): LinkKindColors {
  const colors = defaultLinkKindColors()
  const store = storageOrNull(storage)
  if (!store) return colors
  try {
    const raw = store.getItem(LINK_KINDS_STORAGE_KEY)
    if (!raw) return colors
    const parsed = JSON.parse(raw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return colors
    for (const kind of LINK_KIND_VALUES) {
      const color = normalizeHexColor(parsed[kind])
      if (color) colors[kind] = color
    }
  } catch {
    // повреждённая настройка не должна ломать схему — остаются дефолты
  }
  return colors
}

/** Сохранить настройку (невалидные цвета заменяются дефолтными). */
export function saveLinkKindColors(next: Partial<Record<LinkKind, string>>, storage?: Storage | null): LinkKindColors {
  const colors = defaultLinkKindColors()
  for (const kind of LINK_KIND_VALUES) {
    const color = normalizeHexColor(next[kind])
    if (color) colors[kind] = color
  }
  const store = storageOrNull(storage)
  if (store) {
    try {
      store.setItem(LINK_KINDS_STORAGE_KEY, JSON.stringify(colors))
    } catch {
      // приватный режим/переполнение — цвета применятся на текущей странице
    }
  }
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(LINK_COLORS_CHANGED_EVENT, { detail: colors }))
  }
  return colors
}

/** Сбросить настройку к дефолтным цветам. */
export function resetLinkKindColors(storage?: Storage | null): LinkKindColors {
  const store = storageOrNull(storage)
  if (store) {
    try {
      store.removeItem(LINK_KINDS_STORAGE_KEY)
    } catch {
      // см. saveLinkKindColors
    }
  }
  const colors = defaultLinkKindColors()
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(LINK_COLORS_CHANGED_EVENT, { detail: colors }))
  }
  return colors
}

/** Цвет связи по виду среды; неизвестный вид — цвет «прочее». */
export function linkKindColor(kind: string | null | undefined, colors: LinkKindColors): string {
  return colors[isLinkKind(kind) ? kind : 'other']
}

/** Подпись вида связи: «Труба», «Воздуховод», … */
export function linkKindLabel(kind: string | null | undefined): string {
  return LINK_KINDS.find((item) => item.value === kind)?.label ?? 'Прочее'
}

/**
 * Вид связи из ответа API. Новые данные отдают `link_kind`; для старых связей
 * (и старого бэкенда без поля) вид выводится из `link_type`:
 * cable/overhead/busbar/jumper → cable, internal/… → other.
 */
export function linkKindOf(link: { link_kind?: string | null; link_type?: string | null }): LinkKind {
  if (isLinkKind(link.link_kind)) return link.link_kind
  const type = String(link.link_type ?? '').trim().toLowerCase()
  if (['cable', 'overhead', 'busbar', 'jumper', ''].includes(type)) return 'cable'
  return 'other'
}

export interface UseLinkKindColorsResult {
  colors: LinkKindColors
  /** Локальные правки формы (без сохранения). */
  save: (next: Partial<Record<LinkKind, string>>) => LinkKindColors
  reset: () => LinkKindColors
}

/**
 * Хук настройки. Слушает и своё событие, и `storage` (правка в другой вкладке),
 * поэтому новая палитра применяется на схеме/карте сразу после сохранения.
 */
export function useLinkKindColors(): UseLinkKindColorsResult {
  const [colors, setColors] = useState<LinkKindColors>(() => readLinkKindColors())

  useEffect(() => {
    const sync = () => setColors(readLinkKindColors())
    window.addEventListener(LINK_COLORS_CHANGED_EVENT, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(LINK_COLORS_CHANGED_EVENT, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])

  const save = useCallback((next: Partial<Record<LinkKind, string>>) => {
    const stored = saveLinkKindColors(next)
    setColors(stored)
    return stored
  }, [])

  const reset = useCallback(() => {
    const defaults = resetLinkKindColors()
    setColors(defaults)
    return defaults
  }, [])

  return { colors, save, reset }
}
