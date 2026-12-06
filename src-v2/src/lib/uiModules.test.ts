import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  UI_MODULE_IDS,
  allModulesEnabled,
  cachedUiConfig,
  defaultUiConfig,
  loadUiConfig,
  normalizeUiConfig,
  resetUiConfigCache,
  uiConfigApi,
} from './uiModules'
import type { UiConfig } from './uiModules'

/** Полный ответ backend-формы (как в docs/team/40a-ui-config-db.md §5.1). */
function apiConfig(overrides: Partial<UiConfig> = {}): UiConfig {
  return {
    version: 1,
    catalog_version: '2026-12-06.1',
    site: { id: 'site-1', code: 'zapadny1', name: 'Западный №1' },
    modules: allModulesEnabled(),
    items: [],
    groups: [],
    has_overrides: false,
    ...overrides,
  }
}

afterEach(() => {
  vi.restoreAllMocks()
  resetUiConfigCache()
})

describe('каталог модулей и дефолт «всё включено»', () => {
  it('содержит все 9 модулей этапа 5 и по умолчанию включает каждый', () => {
    expect(UI_MODULE_IDS).toEqual([
      'lighting_masts',
      'lines',
      'cables',
      'schema',
      'inspections',
      'defects',
      'documents',
      'photos',
      'history',
    ])
    const config = defaultUiConfig()
    expect(Object.keys(config.modules).sort()).toEqual([...UI_MODULE_IDS].sort())
    expect(Object.values(config.modules).every(Boolean)).toBe(true)
    expect(config.items).toHaveLength(9)
    expect(config.modules.documents).toBe(true)
    expect(config.modules.history).toBe(true)
  })

  it('без items/groups подставляет локальный каталог с русскими подписями', () => {
    const config = normalizeUiConfig({ version: 1, modules: { cables: false } })
    expect(config.modules.cables).toBe(false)
    expect(config.modules.lighting_masts).toBe(true)
    const labels = config.items.map((item) => item.label)
    expect(labels).toContain('Кабели')
    expect(labels).toContain('Однолинейная схема')
    expect(labels).toContain('Фотографии')
    const tabs = config.groups.find((group) => group.code === 'asset_tabs')
    expect(tabs?.items).toEqual(['documents', 'photos', 'history'])
    // enabled элементов согласован с модулями
    expect(config.items.find((item) => item.id === 'cables')?.enabled).toBe(false)
  })

  it('игнорирует неизвестные id и сохраняет недостающие модули включёнными', () => {
    const config = normalizeUiConfig({
      modules: { cables: false, not_a_module: false },
      site: null,
    })
    expect(config.modules.not_a_module).toBeUndefined()
    expect(config.modules.lines).toBe(true)
    expect(config.modules.cables).toBe(false)
    expect(config.site).toBeNull()
    expect(config.has_overrides).toBe(false)
  })

  it('битый ответ не роняет интерфейс: все модули включены', () => {
    for (const raw of [null, undefined, 42, 'oops', {}, { modules: { cables: 'false' } }]) {
      const config = normalizeUiConfig(raw)
      expect(config.modules.cables).toBe(true)
      expect(config.items.length).toBeGreaterThan(0)
    }
  })
})

describe('загрузка конфигурации один раз на сессию', () => {
  it('повторные вызовы для одного пользователя используют кэш и один запрос', async () => {
    const spy = vi.spyOn(uiConfigApi, 'get').mockResolvedValue(apiConfig())
    const first = await loadUiConfig('user-1')
    const second = await loadUiConfig('user-1')
    expect(spy).toHaveBeenCalledTimes(1)
    expect(second).toBe(first)
    expect(cachedUiConfig('user-1')).toBe(first)
    // другой пользователь — своя загрузка
    await loadUiConfig('user-2')
    expect(spy).toHaveBeenCalledTimes(2)
  })

  it('параллельные вызовы (StrictMode) делят один HTTP-запрос', async () => {
    let resolve!: (value: UiConfig) => void
    const spy = vi.spyOn(uiConfigApi, 'get').mockImplementation(
      () => new Promise<UiConfig>((done) => { resolve = done }),
    )
    const first = loadUiConfig('user-3')
    const second = loadUiConfig('user-3')
    resolve(apiConfig())
    await Promise.all([first, second])
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('после reset кэш перечитывается, ошибка не кэшируется', async () => {
    const spy = vi.spyOn(uiConfigApi, 'get').mockResolvedValue(apiConfig())
    await loadUiConfig('user-4')
    resetUiConfigCache()
    await loadUiConfig('user-4')
    expect(spy).toHaveBeenCalledTimes(2)

    resetUiConfigCache()
    spy.mockRejectedValueOnce(new Error('offline'))
    await expect(loadUiConfig('user-5')).rejects.toThrow('offline')
    expect(cachedUiConfig('user-5')).toBeNull()
  })

  it('force перечитывает конфигурацию (кнопка «Обновить»)', async () => {
    const spy = vi.spyOn(uiConfigApi, 'get').mockResolvedValue(apiConfig())
    await loadUiConfig('user-6')
    await loadUiConfig('user-6', true)
    expect(spy).toHaveBeenCalledTimes(2)
  })
})
