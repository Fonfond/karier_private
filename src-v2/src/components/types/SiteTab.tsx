/**
 * «Типы» → вкладка «Площадка» (этап 4).
 *
 * Название и тип площадки приходят из `GET /api/site` и показываются в шапке,
 * навигации, дашборде, карте и схеме. Здесь админ меняет название и тип
 * (Площадка/Завод/Цех/Подстанция) через `PATCH /api/site` — интерфейс сразу
 * перерисовывается без перезагрузки.
 */

import { useEffect, useState } from 'react'
import { Alert, Badge, Field } from '../ui'
import { ApiError } from '../../lib/api'
import {
  SITE_TYPE_OPTIONS,
  siteApi,
  siteTypeLabel,
  useSite,
} from '../../lib/site'
import type { SiteKind } from '../../lib/site'

export function SiteTab() {
  const { site, loading, error: loadError, applySite } = useSite()
  const [name, setName] = useState('')
  const [siteType, setSiteType] = useState<SiteKind>('quarry')
  const [timezone, setTimezone] = useState('')
  const [crs, setCrs] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    if (!site) return
    setName(site.name)
    setSiteType(site.site_type)
    setTimezone(site.timezone)
    setCrs(site.crs_name)
  }, [site])

  const save = async () => {
    if (name.trim().length < 2) {
      setError('Название площадки: минимум 2 символа')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const updated = await siteApi.update({
        name: name.trim(),
        site_type: siteType,
        timezone: timezone.trim() || undefined,
        crs_name: crs.trim() || undefined,
      })
      applySite(updated)
      setNotice(`Площадка сохранена: ${siteTypeLabel(updated.site_type)} «${updated.name}»`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Не удалось сохранить площадку')
    } finally {
      setBusy(false)
    }
  }

  if (loading && !site) {
    return <p className="text-[13px] text-ink3">Загружаем площадку…</p>
  }

  return (
    <div className="max-w-2xl space-y-3" data-testid="site-tab">
      {loadError ? <Alert kind="error">{loadError}</Alert> : null}
      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}

      <div className="card space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[13px] font-medium">Текущая площадка</span>
          <Badge tone="accent">{siteTypeLabel(site?.site_type)}</Badge>
          {site ? <span className="font-mono text-[11px] text-ink3">{site.code}</span> : null}
        </div>

        <Field label="Название" hint="Показывается в шапке, на дашборде, карте и схеме вместо жёстко зашитого названия">
          <input
            className="input"
            value={name}
            maxLength={128}
            onChange={(event) => setName(event.target.value)}
            placeholder="Западный №1"
          />
        </Field>

        <Field label="Тип площадки" hint="Слово для интерфейса: Площадка / Завод / Цех / Подстанция">
          <select
            className="input"
            value={siteType}
            onChange={(event) => setSiteType(event.target.value as SiteKind)}
          >
            {SITE_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.icon} {option.label}
                {option.value === siteType ? '' : ` (${option.value})`}
              </option>
            ))}
          </select>
        </Field>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Часовой пояс">
            <input
              className="input"
              value={timezone}
              maxLength={64}
              onChange={(event) => setTimezone(event.target.value)}
              placeholder="Asia/Irkutsk"
            />
          </Field>
          <Field label="Система координат">
            <input
              className="input"
              value={crs}
              maxLength={64}
              onChange={(event) => setCrs(event.target.value)}
              placeholder="МСК / СК-42"
            />
          </Field>
        </div>

        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary h-10 px-4 text-[13px]" disabled={busy} onClick={() => void save()}>
            {busy ? 'Сохраняем…' : 'Сохранить площадку'}
          </button>
        </div>

        <p className="text-[11px] text-ink3">
          Тип `quarry` остаётся значением по умолчанию для существующих данных (совместимость с БКРУ-6),
          но в интерфейсе он называется «Площадка». Старые ссылки и API (`pit_id`) не меняются.
        </p>
      </div>
    </div>
  )
}
