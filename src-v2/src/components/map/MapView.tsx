import { useEffect } from 'react'
import L from 'leaflet'
import { useState } from 'react'
import { CircleMarker, ImageOverlay, MapContainer, Marker, Polyline, useMap, useMapEvents } from 'react-leaflet'
import type { GraphEdge } from '../../lib/gis'
import type { AssetBrief, MapLayer } from '../../lib/gis'
import { layerImageObjectUrl } from '../../lib/gis'
import { powerStateOf } from '../../lib/power'
import { linkKindColor, linkKindOf, useLinkKindColors } from '../../lib/linkKinds'

interface MapViewProps {
  layer: MapLayer
  assets: AssetBrief[]
  selectedId: string | null
  onSelect: (id: string) => void
  adding: boolean
  onMapClick: (x: number, y: number) => void
  draft: { x: number; y: number } | null
  history?: Array<{ x: number; y: number }>
  draggable?: boolean
  onDragEnd?: (id: string, x: number, y: number) => void
  links?: GraphEdge[]
  positions?: Record<string, [number, number]>
  onLinkClick?: (id: string) => void
  linkMode?: boolean
  dragFrom?: string | null
  onConnectStart?: (id: string) => void
  vlPath?: Array<{ x: number; y: number }>
  onConnectDrop?: (id: string) => void
}

function markerIcon(asset: AssetBrief, selected: boolean): L.DivIcon {
  const color = asset.type.color ?? '#4C9AFF'
  // Кайма маркера — по электробезопасности: красный под напряжением, зелёный обесточен.
  const power = powerStateOf(asset.status, asset.grounded)
  const size = selected ? 44 : 36
  return L.divIcon({
    className: 'karier-marker',
    html: `
      <span class="karier-marker__body" style="--c:${color};--ring:${power.color};--s:${size}px">
        <span class="karier-marker__icon">${asset.type.icon ?? '●'}</span>
      </span>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  })
}

const draftIcon = L.divIcon({
  className: 'karier-marker karier-marker--draft',
  html: '<span class="karier-marker__body" style="--c:#4C9AFF;--ring:#fff;--s:38px"><span class="karier-marker__icon">＋</span></span>',
  iconSize: [38, 38],
  iconAnchor: [19, 19],
})

function ClickCatcher({ enabled, onClick }: { enabled: boolean; onClick: (x: number, y: number) => void }) {
  useMapEvents({
    click(event) {
      if (!enabled) return
      onClick(event.latlng.lng, event.latlng.lat)
    },
  })
  return null
}

function FitBounds({ bounds }: { bounds: L.LatLngBounds }) {
  const map = useMap()
  useEffect(() => {
    const resize = () => map.invalidateSize()

    // «Заполнить экран», а не «вписать целиком»: на вертикальном телефоне
    // картинка 16:9 иначе превращается в узкую полоску по центру.
    const cover = () => {
      const size = map.getSize()
      const width = bounds.getEast() - bounds.getWest()
      const height = bounds.getNorth() - bounds.getSouth()
      if (!width || !height || !size.x || !size.y) return
      const zoom = Math.max(Math.log2(size.x / width), Math.log2(size.y / height))
      const clamped = Math.min(Math.max(zoom, map.getMinZoom()), map.getMaxZoom())
      map.setView(bounds.getCenter(), clamped, { animate: false })
    }

    const raf = requestAnimationFrame(() => {
      resize()
      cover()
    })
    window.addEventListener('resize', resize)
    window.addEventListener('orientationchange', resize)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
      window.removeEventListener('orientationchange', resize)
    }
  }, [map, bounds])
  return null
}

export function MapView({
  layer,
  assets,
  selectedId,
  onSelect,
  adding,
  onMapClick,
  draft,
  history,
  draggable = false,
  onDragEnd,
  links = [],
  positions = {},
  onLinkClick,
  linkMode = false,
  dragFrom = null,
  onConnectStart,
  vlPath = [],
  onConnectDrop,
}: MapViewProps) {
  const bounds = L.latLngBounds(
    [layer.bounds[0][0], layer.bounds[0][1]],
    [layer.bounds[1][0], layer.bounds[1][1]],
  )
  // Этап 4: цвет линии — по среде связи (link_kind), настраивается админом.
  const { colors: linkColors } = useLinkKindColors()
  const historyPoints: Array<[number, number]> = (history ?? []).map((point) => [point.y, point.x])

  // Подложка защищена авторизацией (S-5): тянем её с Bearer и держим blob-URL,
  // показывая карту без подложки, пока картинка не загрузилась.
  const [layerUrl, setLayerUrl] = useState<string | null>(null)
  useEffect(() => {
    let objectUrl: string | null = null
    let cancelled = false
    layerImageObjectUrl(layer.image_url)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url)
          return
        }
        objectUrl = url
        setLayerUrl(url)
      })
      .catch(() => setLayerUrl(null))
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [layer.image_url])

  return (
    <MapContainer
      crs={L.CRS.Simple}
      bounds={bounds}
      minZoom={layer.min_zoom}
      maxZoom={layer.max_zoom}
      zoomSnap={0.25}
      zoomDelta={0.5}
      maxBounds={bounds.pad(0.25)}
      maxBoundsViscosity={0.9}
      attributionControl={false}
      zoomControl={false}
      className="h-full w-full bg-[#070C10]"
    >
      {layerUrl ? <ImageOverlay url={layerUrl} bounds={bounds} className="karier-layer" /> : null}
      <FitBounds bounds={bounds} />
      <ClickCatcher enabled={adding} onClick={onMapClick} />

      {assets.map((asset) =>
        asset.x === null || asset.y === null ? null : (
          <Marker
            key={asset.id}
            position={[asset.y, asset.x]}
            icon={markerIcon(asset, asset.id === selectedId)}
            draggable={draggable && !linkMode}
            eventHandlers={{
              click: () => onSelect(asset.id),
              mousedown: () => {
                if (linkMode) onConnectStart?.(asset.id)
              },
              mouseup: () => {
                if (linkMode && dragFrom) onConnectDrop?.(asset.id)
              },
              dragend: (event) => {
                if (!onDragEnd) return
                const { lat, lng } = (event.target as L.Marker).getLatLng()
                onDragEnd(asset.id, Math.round(lng * 10) / 10, Math.round(lat * 10) / 10)
              },
            }}
            zIndexOffset={asset.id === selectedId ? 1000 : 0}
          />
        ),
      )}

      {vlPath.length > 1 ? (
        <Polyline
          positions={vlPath.map((point) => [point.y, point.x] as [number, number])}
          pathOptions={{ color: '#4C9AFF', weight: 3, dashArray: '8 6' }}
        />
      ) : null}
      {links.map((link) => {
        const from = positions[link.from_asset_id]
        const to = positions[link.to_asset_id]
        if (!from || !to) return null
        const open = link.state !== 'connected'
        return (
          <Polyline
            key={link.id}
            positions={[from, to]}
            pathOptions={{
              color: linkKindColor(linkKindOf(link), linkColors),
              weight: 3,
              opacity: open ? 0.55 : 0.9,
              dashArray: open ? '8 6' : undefined,
            }}
            eventHandlers={{ click: () => onLinkClick?.(link.id) }}
          />
        )
      })}

      {linkMode && dragFrom && positions[dragFrom] ? (
        <ConnectPreview from={positions[dragFrom]} />
      ) : null}

      {historyPoints.length > 1 ? (
        <>
          <Polyline positions={historyPoints} pathOptions={{ color: '#F5A524', weight: 2, dashArray: '6 6' }} />
          {historyPoints.map((point, index) => (
            <CircleMarker
              key={`move-${index}`}
              center={point}
              radius={4}
              pathOptions={{ color: '#F5A524', fillColor: '#F5A524', fillOpacity: 0.6, weight: 1 }}
            />
          ))}
        </>
      ) : null}

      {draft ? <Marker position={[draft.y, draft.x]} icon={draftIcon} interactive={false} /> : null}
      <MobileMapControls bounds={bounds} />
    </MapContainer>
  )
}

function ConnectPreview({ from }: { from: [number, number] }) {
  const [point, setPoint] = useState<[number, number] | null>(null)
  useMapEvents({
    mousemove(event) {
      setPoint([event.latlng.lat, event.latlng.lng])
    },
  })
  if (!point) return null
  return <Polyline positions={[from, point]} pathOptions={{ color: '#4C9AFF', weight: 2, dashArray: '6 6' }} />
}


/** Крупные кнопки зума и центрирования для телефона (48×48, в зоне большого пальца). */
function MobileMapControls({ bounds }: { bounds: L.LatLngBounds }) {
  const map = useMap()

  const button = 'grid h-12 w-12 place-items-center rounded-xl border border-line bg-surface1/95 text-[22px] text-ink shadow-lg backdrop-blur active:bg-surface2'

  return (
    <div className="pointer-events-none absolute bottom-3 right-3 z-[1001] flex flex-col gap-2 md:bottom-20">
      <button
        type="button"
        className={`pointer-events-auto ${button}`}
        aria-label="Приблизить"
        onClick={() => map.zoomIn()}
      >
        +
      </button>
      <button
        type="button"
        className={`pointer-events-auto ${button}`}
        aria-label="Отдалить"
        onClick={() => map.zoomOut()}
      >
        −
      </button>
      <button
        type="button"
        className={`pointer-events-auto ${button} text-[18px]`}
        aria-label="Центрировать карту"
        onClick={() => map.fitBounds(bounds, { animate: true })}
        title="Центр площадки"
      >
        ⌖
      </button>
      <button
        type="button"
        className={`pointer-events-auto ${button} text-[18px]`}
        aria-label="Моё положение"
        title="Моё положение"
        onClick={() => {
          if (!navigator.geolocation) return
          navigator.geolocation.getCurrentPosition(
            () => map.fitBounds(bounds, { animate: true }),
            () => map.fitBounds(bounds, { animate: true }),
            { timeout: 4000 },
          )
        }}
      >
        ◎
      </button>
    </div>
  )
}
