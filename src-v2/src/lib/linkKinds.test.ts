/** Тесты универсальных видов связей и палитры (этап 4). */

import { describe, expect, it } from 'vitest'
import {
  LINK_KINDS,
  LINK_KINDS_STORAGE_KEY,
  defaultLinkKindColors,
  linkKindColor,
  linkKindLabel,
  linkKindOf,
  normalizeHexColor,
  readLinkKindColors,
  resetLinkKindColors,
  saveLinkKindColors,
} from './linkKinds'

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial))
  return {
    get length() {
      return data.size
    },
    clear: () => data.clear(),
    getItem: (key: string) => data.get(key) ?? null,
    key: (index: number) => Array.from(data.keys())[index] ?? null,
    removeItem: (key: string) => void data.delete(key),
    setItem: (key: string, value: string) => void data.set(key, value),
  } as Storage
}

describe('виды связей', () => {
  it('пять сред: кабель, труба, воздуховод, сигнал, прочее', () => {
    expect(LINK_KINDS.map((item) => item.value)).toEqual(['cable', 'pipe', 'air', 'signal', 'other'])
    expect(LINK_KINDS.map((item) => item.label)).toEqual([
      'Кабель',
      'Труба',
      'Воздуховод',
      'Сигнал',
      'Прочее',
    ])
  })

  it('дефолтные цвета заданы для каждой среды и валидны', () => {
    const colors = defaultLinkKindColors()
    for (const item of LINK_KINDS) {
      expect(colors[item.value]).toBe(item.color)
      expect(normalizeHexColor(colors[item.value])).toBe(item.color)
    }
  })

  it('linkKindOf: явный link_kind важнее link_type, старые связи выводятся из типа', () => {
    expect(linkKindOf({ link_kind: 'pipe', link_type: 'cable' })).toBe('pipe')
    expect(linkKindOf({ link_type: 'cable' })).toBe('cable')
    expect(linkKindOf({ link_type: 'overhead' })).toBe('cable')
    expect(linkKindOf({ link_type: 'busbar' })).toBe('cable')
    expect(linkKindOf({ link_type: 'jumper' })).toBe('cable')
    expect(linkKindOf({ link_type: 'internal' })).toBe('other')
    expect(linkKindOf({})).toBe('cable')
    expect(linkKindOf({ link_kind: 'bogus', link_type: 'internal' })).toBe('other')
  })

  it('цвет и подпись по виду среды', () => {
    const colors = defaultLinkKindColors()
    expect(linkKindColor('pipe', colors)).toBe(colors.pipe)
    expect(linkKindColor('unknown', colors)).toBe(colors.other)
    expect(linkKindLabel('signal')).toBe('Сигнал')
    expect(linkKindLabel(null)).toBe('Прочее')
  })
})

describe('normalizeHexColor', () => {
  it('принимает #RGB и #RRGGBB, приводит к верхнему регистру', () => {
    expect(normalizeHexColor('#abc')).toBe('#AABBCC')
    expect(normalizeHexColor(' #4c9aff ')).toBe('#4C9AFF')
  })

  it('отклоняет мусор и короткие/длинные значения', () => {
    expect(normalizeHexColor('red')).toBeNull()
    expect(normalizeHexColor('#12')).toBeNull()
    expect(normalizeHexColor('#1234567')).toBeNull()
    expect(normalizeHexColor(null)).toBeNull()
    expect(normalizeHexColor(42)).toBeNull()
  })
})

describe('хранение палитры', () => {
  it('без настройки возвращаются дефолты', () => {
    expect(readLinkKindColors(memoryStorage())).toEqual(defaultLinkKindColors())
  })

  it('сохранённые цвета читаются, неизвестные ключи игнорируются', () => {
    const store = memoryStorage({
      [LINK_KINDS_STORAGE_KEY]: JSON.stringify({ pipe: '#008000', air: 'not-a-color', bogus: '#123456' }),
    })
    const colors = readLinkKindColors(store)
    expect(colors.pipe).toBe('#008000')
    expect(colors.air).toBe(defaultLinkKindColors().air)
    expect(colors).not.toHaveProperty('bogus')
  })

  it('битый JSON не ломает чтение', () => {
    const store = memoryStorage({ [LINK_KINDS_STORAGE_KEY]: '{oops' })
    expect(readLinkKindColors(store)).toEqual(defaultLinkKindColors())
  })

  it('save сохраняет нормализованные цвета, reset возвращает дефолты', () => {
    const store = memoryStorage()
    const saved = saveLinkKindColors({ cable: '#f00', pipe: 'bad' }, store)
    expect(saved.cable).toBe('#FF0000')
    expect(saved.pipe).toBe(defaultLinkKindColors().pipe)
    expect(JSON.parse(store.getItem(LINK_KINDS_STORAGE_KEY) ?? '{}')).toMatchObject({ cable: '#FF0000' })

    const defaults = resetLinkKindColors(store)
    expect(defaults).toEqual(defaultLinkKindColors())
    expect(store.getItem(LINK_KINDS_STORAGE_KEY)).toBeNull()
  })
})
