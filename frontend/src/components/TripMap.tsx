import 'maplibre-gl/dist/maplibre-gl.css'
import {
  type CanvasSource,
  type GeoJSONSource,
  LngLatBounds,
  Map as MapView,
  type MapLayerMouseEvent,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { memo, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { formatNumber, formatTime } from '../lib/format'
import { Heatmap } from '../lib/heatmap'
import { MeasuredLine, mileAtHour, riskStretches } from '../lib/line'
import { RISK_LEVELS, riskLabel } from '../lib/risk'
import type { Checkpoint, CorridorForecast, HeatLayer, Plan } from '../types'

setWorkerUrl(workerUrl)

const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
const HEAT = 'heatmap'
const TRAIL_POINTS = 120

interface Props {
  plan: Plan | null
  forecast: CorridorForecast | null
  layer: HeatLayer
  hour: number
  routeId: number
  checkpoint: number | null
  onSelectCheckpoint: (routeId: number, index: number | null) => void
}

const RISK_COLOR = [
  'match', ['get', 'level'],
  ...RISK_LEVELS.flatMap(({ color }, level) => [level, color]),
  '#888',
] as unknown as string

export default memo(function TripMap(props: Props) {
  const { plan, forecast, layer, hour, routeId, checkpoint, onSelectCheckpoint } = props
  const container = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapView | null>(null)
  const [failed, setFailed] = useState(false)
  const selectCheckpoint = useRef(onSelectCheckpoint)
  selectCheckpoint.current = onSelectCheckpoint

  useEffect(() => {
    let view: MapView
    try {
      view = new MapView({
        container: container.current!,
        style: STYLE_URL,
        bounds: [[-124, 25], [-68, 49]],
        fitBoundsOptions: { padding: 20 },
        attributionControl: { compact: true },
        dragRotate: false,
        pitchWithRotate: false,
      })
    } catch {
      setFailed(true) // No WebGL on this device
      return
    }
    view.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    view.on('load', () => {
      addTripLayers(view, (id, index) => selectCheckpoint.current(id, index))
      setMap(view)
    })
    return () => {
      setMap(null)
      view.remove()
    }
  }, [])

  // Routes and checkpoints
  const lines = useMemo(
    () => new Map(plan?.routes.map((route) => [route.id, new MeasuredLine(route.line, route.miles)])),
    [plan],
  )
  useEffect(() => {
    if (!map || !plan) return
    const { roads, stops } = tripFeatures(plan, lines)
    map.getSource<GeoJSONSource>('roads')!.setData(roads)
    map.getSource<GeoJSONSource>('stops')!.setData(stops)

    const ends = [plan.trip.origin, plan.trip.destination].map((place, i) =>
      new Marker({ element: makeElement(i ? 'end-pin' : 'start-pin'), anchor: 'center' })
        .setLngLat([place.lon, place.lat])
        .addTo(map),
    )
    const bounds = new LngLatBounds()
    plan.routes.forEach((route) => route.line.forEach((point) => bounds.extend(point)))
    const small = map.getContainer().clientWidth < 600
    const dock = map.getContainer().parentElement!.querySelector('.dock')?.clientHeight ?? 0
    map.fitBounds(bounds, {
      padding: { top: 40, left: 40, right: small ? 40 : 60, bottom: dock + 40 },
      duration: matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 900,
    })
    return () => ends.forEach((marker) => marker.remove())
  }, [map, plan, lines])

  useEffect(() => {
    if (map) highlightRoute(map, routeId)
  }, [map, routeId, plan])

  // Heatmap: build once per forecast, then only repaint when the hour or layer changes
  const heatmap = useMemo(
    () => {
      if (!forecast || !plan) return null
      const trail = plan.routes.flatMap((option) => lines.get(option.id)!.sample(TRAIL_POINTS))
      return new Heatmap(forecast, plan.corridor.reach_miles, trail)
    },
    [forecast, plan, lines],
  )
  useEffect(() => {
    if (!map || !heatmap) return
    map.addSource(HEAT, {
      type: 'canvas',
      canvas: heatmap.canvas,
      coordinates: heatmap.corners,
      animate: false,
    })
    map.addLayer(
      {
        id: HEAT,
        type: 'raster',
        source: HEAT,
        paint: { 'raster-fade-duration': 0, 'raster-resampling': 'linear' },
      },
      'road-casing',
    )
    return () => {
      if (!map.getLayer(HEAT)) return
      map.removeLayer(HEAT)
      map.removeSource(HEAT)
    }
  }, [map, heatmap])
  useEffect(() => {
    if (!map || !heatmap) return
    heatmap.draw(layer, hour)
    const source = map.getSource<CanvasSource>(HEAT)
    source?.play() // Playing then pausing copies the canvas to the map once
    source?.pause()
    map.triggerRepaint()
  }, [map, heatmap, layer, hour])

  // The truck, at the hour on the slider
  const truck = useRef<Marker | null>(null)
  const route = plan?.routes.find((option) => option.id === routeId)
  const line = lines.get(routeId)
  useEffect(() => {
    if (!map || !plan || !route || !line) return
    const position = line.at(mileAtHour(route, plan.trip.departure, hour))
    truck.current ??= new Marker({ element: makeElement('truck-pin') })
    truck.current.setLngLat(position).addTo(map)
  }, [map, plan, route, line, hour])
  useEffect(
    () => () => {
      truck.current?.remove()
      truck.current = null
    },
    [map],
  )

  const stop = checkpoint === null ? undefined : route?.checkpoints[checkpoint]

  return (
    <>
      <div ref={container} className="map" role="region" aria-label="Route map" />
      {failed && (
        <p className="map-note">This browser cannot show the map. The routes are listed beside it.</p>
      )}
      {map && stop && (
        <CheckpointPopup map={map} checkpoint={stop} onClose={() => onSelectCheckpoint(routeId, null)} />
      )}
    </>
  )
})

function addTripLayers(map: MapView, onSelect: (routeId: number, index: number) => void) {
  const empty = { type: 'FeatureCollection' as const, features: [] }
  map.addSource('roads', { type: 'geojson', data: empty })
  map.addSource('stops', { type: 'geojson', data: empty })
  // Drawn under the place names, so towns stay readable.
  const labels = map.getStyle().layers.find((style) => style.type === 'symbol')?.id
  const layout = { 'line-join': 'round', 'line-cap': 'round' } as const
  map.addLayer({ id: 'road-casing', type: 'line', source: 'roads', layout }, labels)
  map.addLayer(
    { id: 'road-risk', type: 'line', source: 'roads', layout, paint: { 'line-color': RISK_COLOR } },
    labels,
  )
  map.addLayer({
    id: 'stops',
    type: 'circle',
    source: 'stops',
    paint: { 'circle-color': RISK_COLOR, 'circle-stroke-color': '#fff' },
  })
  map.on('click', 'stops', (event: MapLayerMouseEvent) => {
    const feature = event.features?.[0]
    if (feature) onSelect(feature.properties.route, feature.properties.index)
  })
  map.on('mouseenter', 'stops', () => (map.getCanvas().style.cursor = 'pointer'))
  map.on('mouseleave', 'stops', () => (map.getCanvas().style.cursor = ''))
}

/** The chosen route is wide and on top. The others stay visible, but thinner. */
function highlightRoute(map: MapView, routeId: number) {
  const chosen = <T,>(yes: T, no: T) => ['case', ['==', ['get', 'route'], routeId], yes, no] as never
  for (const id of ['road-casing', 'road-risk']) {
    map.setLayoutProperty(id, 'line-sort-key', chosen(1, 0))
  }
  map.setPaintProperty('road-casing', 'line-color', chosen('#16283c', '#ffffff'))
  map.setPaintProperty('road-casing', 'line-width', chosen(9, 6))
  map.setPaintProperty('road-risk', 'line-width', chosen(5.5, 3))
  map.setLayoutProperty('stops', 'circle-sort-key', chosen(1, 0))
  map.setPaintProperty('stops', 'circle-radius', [
    'interpolate', ['linear'], ['zoom'],
    4, chosen(3.2, 1.6),
    8, chosen(7, 4),
  ] as never)
  map.setPaintProperty('stops', 'circle-stroke-width', chosen(1.6, 0.8))
}

function tripFeatures(plan: Plan, lines: Map<number, MeasuredLine>) {
  const roads = plan.routes.flatMap((route) =>
    riskStretches(route).map((stretch) => ({
      type: 'Feature' as const,
      properties: { route: route.id, level: stretch.level },
      geometry: {
        type: 'LineString' as const,
        coordinates: lines.get(route.id)!.between(stretch.from, stretch.to),
      },
    })),
  )
  const stops = plan.routes.flatMap((route) =>
    route.checkpoints.map((checkpoint, index) => ({
      type: 'Feature' as const,
      properties: { route: route.id, index, level: checkpoint.level },
      geometry: { type: 'Point' as const, coordinates: [checkpoint.lon, checkpoint.lat] },
    })),
  )
  return {
    roads: { type: 'FeatureCollection' as const, features: roads },
    stops: { type: 'FeatureCollection' as const, features: stops },
  }
}

function makeElement(className: string): HTMLElement {
  const element = document.createElement('div')
  element.className = className
  return element
}

interface PopupProps {
  map: MapView
  checkpoint: Checkpoint
  onClose: () => void
}

function CheckpointPopup({ map, checkpoint, onClose }: PopupProps) {
  const [content] = useState(() => document.createElement('div'))
  const close = useRef(onClose)
  close.current = onClose

  useEffect(() => {
    const popup = new Popup({ offset: 12, maxWidth: '260px', focusAfterOpen: false })
      .setLngLat([checkpoint.lon, checkpoint.lat])
      .setDOMContent(content)
      .addTo(map)
    const closed = () => close.current()
    popup.on('close', closed)
    if (!map.getBounds().contains([checkpoint.lon, checkpoint.lat])) {
      map.easeTo({ center: [checkpoint.lon, checkpoint.lat] })
    }
    return () => {
      popup.off('close', closed)
      popup.remove()
    }
  }, [map, checkpoint, content])

  return createPortal(
    <div className="stop-details">
      <strong>
        Mile {formatNumber(checkpoint.mile)}: {riskLabel(checkpoint.level)}
      </strong>
      <span>{formatTime(checkpoint.eta, checkpoint.timezone)}</span>
      {checkpoint.reasons.length > 0 && <span>{checkpoint.reasons.join(', ')}</span>}
      <dl>
        <dt>Wind</dt>
        <dd>
          {checkpoint.wind_mph.toFixed(0)} mph, gusts {checkpoint.gust_mph.toFixed(0)}
        </dd>
        <dt>Rain</dt>
        <dd>{checkpoint.rain_in_hr.toFixed(2)} in/hr</dd>
        <dt>Snow</dt>
        <dd>{checkpoint.snow_in_hr.toFixed(1)} in/hr</dd>
        <dt>Temperature</dt>
        <dd>{checkpoint.temperature_f}°F</dd>
      </dl>
    </div>,
    content,
  )
}
