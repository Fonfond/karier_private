/**
 * Условная видимость элементов интерфейса по модулям (этап 5).
 *
 * Чистые функции без React — их проверяют unit-тесты. Компоненты (меню,
 * дашборд, карта, карточка объекта) применяют эти правила к feature-flags из
 * `useUiModules()`.
 */

export type ModuleFlags = Record<string, boolean>

/** Модуль включён, если флага нет (совместимость со старыми/частичными ответами). */
export function moduleEnabled(modules: ModuleFlags, id: string): boolean {
  return modules[id] !== false
}

// --- фильтры карты ---------------------------------------------------------

export interface MapCategoryOption {
  /** Ключ выбранного фильтра (`null` — «Все»). */
  key: string | null
  /** Подпись кнопки. */
  label: string
  /** Категории типов оборудования, которые попадают в фильтр. */
  categories?: readonly string[]
}

/**
 * Фильтры карты. «Линии» объединяют опоры ВЛ (`pole`) и линейные объекты
 * (`line`), «Освещение» — мачты (`lighting`).
 */
export const MAP_CATEGORY_OPTIONS: readonly MapCategoryOption[] = [
  { key: null, label: 'Все' },
  { key: 'source', label: 'Источники' },
  { key: 'equipment', label: 'Оборудование' },
  { key: 'mobile', label: 'Мобильные' },
  { key: 'lines', label: 'Линии', categories: ['line', 'pole'] },
  { key: 'lighting', label: 'Освещение', categories: ['lighting'] },
]

/** Скрыть фильтры освещения/линий, если их модули выключены. */
export function visibleMapCategories(modules: ModuleFlags): MapCategoryOption[] {
  return MAP_CATEGORY_OPTIONS.filter((option) => {
    if (option.key === 'lines') return moduleEnabled(modules, 'lines')
    if (option.key === 'lighting') return moduleEnabled(modules, 'lighting_masts')
    return true
  })
}

/** Подходит ли объект под выбранный фильтр карты. */
export function assetMatchesMapCategory(
  typeCategory: string,
  option: MapCategoryOption | null | undefined,
): boolean {
  if (!option || option.key === null) return true
  if (option.categories) return option.categories.includes(typeCategory)
  return typeCategory === option.key
}

// --- вкладки карточки объекта ---------------------------------------------

export type AssetCardTabKey = 'passport' | 'photos' | 'docs' | 'history' | 'maintenance'

export interface AssetTabSource {
  type: {
    code?: string | null
    equipment_class?: string | null
    has_maintenance?: boolean
  }
  cell_kind?: string | null
}

/**
 * Внутренние ячейки составных объектов (БКРУ/ПС/КТП): у них нет собственного
 * документооборота и фотоархива — документы и фото относятся к родительскому
 * комплексу, а в карточке ячейки остаются паспорт и история переключений.
 */
export function isInternalCell(asset: AssetTabSource): boolean {
  return asset.type.equipment_class === 'cell' || asset.type.code === 'cell'
}

/**
 * Видимые вкладки карточки: базовые всегда, «Фото»/«Документы» — при включённых
 * модулях и только для объектов, у которых они имеют смысл; «ТО» — как раньше,
 * по флагу типа `has_maintenance`.
 */
export function assetCardTabKeys(asset: AssetTabSource, modules: ModuleFlags): AssetCardTabKey[] {
  const keys: AssetCardTabKey[] = ['passport']
  const cell = isInternalCell(asset)
  if (!cell && moduleEnabled(modules, 'photos')) keys.push('photos')
  if (!cell && moduleEnabled(modules, 'documents')) keys.push('docs')
  if (moduleEnabled(modules, 'history')) keys.push('history')
  if (asset.type.has_maintenance) keys.push('maintenance')
  return keys
}
