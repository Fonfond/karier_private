/** Тесты универсальных подписей площадки (этап 4). */

import { describe, expect, it } from 'vitest'
import {
  SITE_TYPE_OPTIONS,
  siteCaption,
  siteTitle,
  siteTypeIcon,
  siteTypeLabel,
  siteTypePrepositional,
} from './site'
import type { SiteOut } from './site'

function site(partial: Partial<SiteOut> = {}): SiteOut {
  return {
    id: 's1',
    code: 'zapadny1',
    name: 'Западный №1',
    site_type: 'quarry',
    timezone: 'Asia/Irkutsk',
    crs_name: 'МСК',
    is_active: true,
    ...partial,
  }
}

describe('тип площадки', () => {
  it('для каждого типа своё слово: Площадка/Завод/Цех/Подстанция', () => {
    expect(siteTypeLabel('quarry')).toBe('Площадка')
    expect(siteTypeLabel('plant')).toBe('Завод')
    expect(siteTypeLabel('shop')).toBe('Цех')
    expect(siteTypeLabel('substation')).toBe('Подстанция')
    expect(siteTypeLabel('other')).toBe('Площадка')
  })

  it('неизвестный/пустой тип не показывает отраслевое слово', () => {
    expect(siteTypeLabel(null)).toBe('Площадка')
    expect(siteTypeLabel('bogus')).toBe('Площадка')
  })

  it('предложный падеж для «Сводки по …»', () => {
    expect(siteTypePrepositional('quarry')).toBe('площадке')
    expect(siteTypePrepositional('plant')).toBe('заводу')
    expect(siteTypePrepositional('shop')).toBe('цеху')
    expect(siteTypePrepositional('substation')).toBe('подстанции')
    expect(siteTypePrepositional(undefined)).toBe('площадке')
  })

  it('иконки типов заданы', () => {
    expect(SITE_TYPE_OPTIONS).toHaveLength(5)
    expect(siteTypeIcon('plant')).toBe('🏭')
  })
})

describe('название площадки', () => {
  it('берётся из API (site.name)', () => {
    expect(siteTitle(site())).toBe('Западный №1')
    expect(siteCaption(site({ site_type: 'plant', name: 'ГОК-2' }))).toBe('Завод «ГОК-2»')
  })

  it('без площадки/имени — нейтральная подпись, а не отраслевое слово', () => {
    expect(siteTitle(null)).toBe('Площадка')
    expect(siteTitle(site({ name: '   ' }))).toBe('Площадка')
    expect(siteCaption(null)).toBe('Площадка')
  })
})
