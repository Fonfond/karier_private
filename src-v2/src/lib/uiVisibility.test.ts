import { describe, expect, it } from 'vitest'
import { allModulesEnabled } from './uiModules'
import {
  MAP_CATEGORY_OPTIONS,
  assetCardTabKeys,
  assetMatchesMapCategory,
  isInternalCell,
  moduleEnabled,
  visibleMapCategories,
} from './uiVisibility'

const ALL = allModulesEnabled()

describe('фильтры карты и модули', () => {
  it('по умолчанию показывает все фильтры, включая «Линии» и «Освещение»', () => {
    const keys = visibleMapCategories(ALL).map((option) => option.key)
    expect(keys).toEqual([null, 'source', 'equipment', 'mobile', 'lines', 'lighting'])
    expect(MAP_CATEGORY_OPTIONS[0].key).toBeNull()
  })

  it('выключает фильтр освещения вместе с модулем мачт', () => {
    const keys = visibleMapCategories({ ...ALL, lighting_masts: false }).map((option) => option.key)
    expect(keys).not.toContain('lighting')
    expect(keys).toContain('lines')
  })

  it('выключает фильтр линий вместе с модулем lines', () => {
    const keys = visibleMapCategories({ ...ALL, lines: false }).map((option) => option.key)
    expect(keys).not.toContain('lines')
    expect(keys).toContain('lighting')
  })

  it('фильтр «Линии» покрывает опоры и линейные объекты', () => {
    const lines = visibleMapCategories(ALL).find((option) => option.key === 'lines')
    expect(assetMatchesMapCategory('pole', lines)).toBe(true)
    expect(assetMatchesMapCategory('line', lines)).toBe(true)
    expect(assetMatchesMapCategory('lighting', lines)).toBe(false)
    // «Все» пропускает любой тип, обычный фильтр — только свой
    expect(assetMatchesMapCategory('pole', MAP_CATEGORY_OPTIONS[0])).toBe(true)
    const mobile = visibleMapCategories(ALL).find((option) => option.key === 'mobile')
    expect(assetMatchesMapCategory('pole', mobile)).toBe(false)
    expect(assetMatchesMapCategory('mobile', mobile)).toBe(true)
  })

  it('неизвестный/отсутствующий флаг модуля считается включённым', () => {
    expect(moduleEnabled({}, 'cables')).toBe(true)
    expect(moduleEnabled({ cables: false }, 'cables')).toBe(false)
  })
})

function tabKeys(asset: Parameters<typeof assetCardTabKeys>[0], modules = ALL) {
  return assetCardTabKeys(asset, modules)
}

const KTP = { type: { code: 'ktp', equipment_class: 'transformer_assembly', has_maintenance: false } }
const TRUCK = { type: { code: 'cuckoo', equipment_class: 'mobile', has_maintenance: true } }
const CELL = { type: { code: 'cell', equipment_class: 'cell' }, cell_kind: 'breaker' }
const CABLE = { type: { code: 'cable', equipment_class: 'cable' } }

describe('вкладки карточки объекта', () => {
  it('по умолчанию показывает Паспорт/Фото/Документы/История', () => {
    expect(tabKeys(KTP)).toEqual(['passport', 'photos', 'docs', 'history'])
    expect(tabKeys(CABLE)).toEqual(['passport', 'photos', 'docs', 'history'])
  })

  it('«ТО» остаётся только для типов с обслуживанием (смысл типа)', () => {
    expect(tabKeys(TRUCK)).toContain('maintenance')
    expect(tabKeys(KTP)).not.toContain('maintenance')
  })

  it('внутренняя ячейка не показывает документы/фото, но историю сохраняет', () => {
    expect(isInternalCell(CELL)).toBe(true)
    expect(isInternalCell(KTP)).toBe(false)
    expect(tabKeys(CELL)).toEqual(['passport', 'history'])
  })

  it('выключенные модули скрывают свои вкладки', () => {
    expect(tabKeys(KTP, { ...ALL, photos: false })).toEqual(['passport', 'docs', 'history'])
    expect(tabKeys(KTP, { ...ALL, documents: false })).toEqual(['passport', 'photos', 'history'])
    expect(tabKeys(KTP, { ...ALL, history: false })).toEqual(['passport', 'photos', 'docs'])
    expect(
      tabKeys(KTP, { ...ALL, photos: false, documents: false, history: false }),
    ).toEqual(['passport'])
  })
})
