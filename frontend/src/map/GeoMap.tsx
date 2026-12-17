import type { FeatureCollection, Geometry } from 'geojson'
import { type CanvasSource, type GeoJSONSource, type Map as MapLibre, Marker, NavigationControl, ScaleControl } from 'maplibre-gl'
import { useEffect, useRef, useState } from 'react'
import { type Paint, painter } from '../lib/colors'
import type { Frame, Raster } from '../lib/projection'
import { useApp } from '../lib/store'
import type { CellBrief, CellValues, Meta } from '../lib/types'
import { anchorLayer, createMap } from './mapStyle'
import { useDraw } from './useDraw'

export interface DataLayer { key: string; paint: Paint; values: CellValues; opacity: number }

interface Props {
  meta: Meta
  raster: Raster
  values: CellValues | undefined        // variable de riesgo
  paint: Paint
  outline: Geometry | null
  layers: DataLayer[]
  overlays: Record<string, FeatureCollection | undefined>
  top?: CellBrief[]
  controls?: boolean
  onReady?: (m: MapLibre | null) => void
  tooltip: (cell: number) => string
}

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }
const OVERLAY_STYLE: Record<string, { color: string; width: number }> = {
  roads: { color: '#33404d', width: 1.2 }, rivers: { color: '#2370cd', width: 1.2 },
  provinces: { color: '#10263f', width: 2 }, municipalities: { color: '#10263f', width: 1.2 }, landslides: { color: '#8a1f6b', width: 1.2 },
}

/** Desde este acercamiento se dibuja solo lo que se ve, con más detalle. */
const NEAR = 9.5

interface Image { canvas: HTMLCanvasElement; frame: Frame; colors?: Uint32Array }
/** Un mismo dato en dos imágenes: la región entera y el encuadre actual. */
interface Pair { whole: Image; near: Image }

function nearFrame(m: MapLibre, raster: Raster): Frame {
  const b = m.getBounds(), dx = (b.getEast() - b.getWest()) * 0.25, dy = (b.getNorth() - b.getSouth()) * 0.25
  return raster.frame([b.getWest() - dx, b.getSouth() - dy, b.getEast() + dx, b.getNorth() + dy], m.getZoom() < 11 ? 4 : 8)
}

function addPair(m: MapLibre, id: string, raster: Raster, before?: string): Pair {
  const add = (key: string, frame: Frame, zoom: object): Image => {
    const canvas = Object.assign(document.createElement('canvas'), { width: frame.width, height: frame.height })
    m.addSource(key, { type: 'canvas', canvas, animate: false, coordinates: frame.corners })
    m.addLayer({ id: key, type: 'raster', source: key, ...zoom, paint: { 'raster-resampling': 'nearest', 'raster-fade-duration': 0, 'raster-opacity': 0 } }, before)
    return { canvas, frame }
  }
  const tiny: Frame = { width: 1, height: 1, index: new Int32Array([-1]), corners: raster.whole.corners }
  return { whole: add(id, raster.whole, { maxzoom: NEAR }), near: add(`${id}-near`, tiny, { minzoom: NEAR }) }
}

function paintImage(m: MapLibre, id: string, image: Image, colors: Uint32Array | undefined) {
  const { canvas, frame: { width, height, index, corners } } = image
  const source = m.getSource<CanvasSource>(id)
  if (!colors || !source) return
  if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height })
  const context = canvas.getContext('2d')!, data = context.createImageData(width, height), pixels = new Uint32Array(data.data.buffer)
  for (let i = 0; i < pixels.length; i++) pixels[i] = index[i] < 0 ? 0 : colors[index[i]] // 0 es transparente
  context.putImageData(data, 0, 0)
  source.setCoordinates(corners)
  source.play() // con `animate: false`, encender y pausar es la forma de volver a subir la imagen
  source.pause()
  m.triggerRepaint()
}

function drawPair(m: MapLibre, id: string, pair: Pair, values: CellValues, paint: Paint) {
  const color = painter(paint), colors = new Uint32Array(values.length)
  for (let i = 0; i < colors.length; i++) colors[i] = color(values[i])
  pair.whole.colors = pair.near.colors = colors
  paintImage(m, id, pair.whole, colors)
  if (m.getZoom() >= NEAR) paintImage(m, `${id}-near`, pair.near, colors)
}

const setOpacity = (m: MapLibre, id: string, v: number) => { for (const x of [id, `${id}-near`]) m.setPaintProperty(x, 'raster-opacity', v) }

export function GeoMap({ meta, raster, values, paint, outline, layers, overlays, top, controls, onReady, tooltip }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapLibre | null>(null)
  const { base, relief, riskOpacity, cell, focus, draw, set } = useApp()
  const live = useRef({ tooltip, draw, values })
  live.current = { tooltip, draw, values }
  const images = useRef(new Map<string, Pair>())
  useDraw(map)

  // Creación: una sola vez por mapa.
  useEffect(() => {
    let dead = false
    let m: MapLibre | undefined
    const [w, s, e, n] = meta.region.bbox
    createMap(box.current!, { bounds: [w, s, e, n], fitBoundsOptions: { padding: 12 } }).then((created) => {
      m = created
      if (dead) return m.remove()
      const before = anchorLayer(m)
      images.current = new Map([['risk', addPair(m, 'risk', raster, before)]])
      // Al terminar de moverse se recalcula el encuadre cercano para todas las capas.
      const refresh = () => {
        if (created.getZoom() < NEAR) return
        const frame = nearFrame(created, raster)
        for (const [id, pair] of images.current) { pair.near.frame = frame; paintImage(created, `${id}-near`, pair.near, pair.near.colors) }
      }
      m.on('moveend', refresh)
      m.addSource('zone', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'zone', type: 'line', source: 'zone', paint: { 'line-color': '#10263f', 'line-width': 2.2 } })
      m.addSource('cell', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'cell', type: 'line', source: 'cell', paint: { 'line-color': '#10263f', 'line-width': 2.5 } })
      m.addSource('draft', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'draft-fill', type: 'fill', source: 'draft', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': '#17629a', 'fill-opacity': 0.12 } })
      m.addLayer({ id: 'draft-line', type: 'line', source: 'draft', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#17629a', 'line-width': 2 } })
      m.addLayer({ id: 'draft-point', type: 'circle', source: 'draft', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 5, 'circle-color': '#17629a', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
      const hit = (ev: { lngLat: { lng: number; lat: number } }) => {
        const id = raster.cellAt(ev.lngLat.lng, ev.lngLat.lat), v = live.current.values
        return id >= 0 && v ? id : null
      }
      m.on('mousemove', (ev) => {
        if (!tip.current) return
        const id = live.current.draw ? null : hit(ev)
        if (id === null) return void (tip.current.style.opacity = '0')
        tip.current.textContent = live.current.tooltip(id)
        tip.current.style.transform = `translate(${ev.point.x + 14}px, ${ev.point.y + 14}px)`
        tip.current.style.opacity = '1'
      })
      m.on('mouseout', () => { if (tip.current) tip.current.style.opacity = '0' })
      m.on('click', (ev) => {
        const id = hit(ev)
        if (!live.current.draw && id !== null) set({ cell: id })
      })
      setMap(m)
      onReady?.(m)
    })
    return () => {
      dead = true
      onReady?.(null)
      m?.remove()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meta, raster])

  useEffect(() => {
    if (!map || !controls) return
    const nav = new NavigationControl({ visualizePitch: true }), scale = new ScaleControl({ unit: 'metric' })
    map.addControl(nav, 'top-right')
    map.addControl(scale, 'bottom-right')
    return () => { map.removeControl(nav); map.removeControl(scale) }
  }, [map, controls])

  useEffect(() => {
    if (map && values) drawPair(map, 'risk', images.current.get('risk')!, values, paint)
  }, [map, values, paint])

  // El mapa nace antes de que el panel tenga su tamaño final: con el primer resultado se encuadra de nuevo.
  const framed = useRef(false)
  useEffect(() => {
    if (!map || !values || framed.current) return
    framed.current = true
    map.resize()
    if (!useApp.getState().focus) map.fitBounds(meta.region.bbox, { padding: { top: controls ? 56 : 12, bottom: 12, left: 12, right: 12 }, duration: 0 })
  }, [map, values, meta, controls])

  useEffect(() => { if (map) setOpacity(map, 'risk', values ? riskOpacity : 0) }, [map, riskOpacity, !values])

  useEffect(() => {
    map?.getSource<GeoJSONSource>('zone')?.setData(outline ? { type: 'Feature', properties: {}, geometry: outline } : EMPTY)
  }, [map, outline])

  useEffect(() => {
    map?.getSource<GeoJSONSource>('cell')?.setData(cell === null ? EMPTY : { type: 'Feature', properties: {}, geometry: raster.polygon(cell) })
  }, [map, raster, cell])

  useEffect(() => {
    if (!map) return
    map.setLayoutProperty('satellite', 'visibility', base === 'satellite' ? 'visible' : 'none')
    map.setPaintProperty('hillshade', 'hillshade-exaggeration', base === 'satellite' ? 0 : 0.35)
  }, [map, base])

  const hadRelief = useRef(false)
  useEffect(() => {
    if (!map || relief === hadRelief.current) return
    hadRelief.current = relief
    map.setTerrain(relief ? { source: 'dem', exaggeration: 1.3 } : null)
    map.easeTo({ pitch: relief ? 58 : 0, bearing: relief ? 20 : 0, duration: 900 })
  }, [map, relief])

  // Capas de datos activas, cada una con su opacidad.
  useEffect(() => {
    if (!map) return
    const wanted = new Set(layers.map((l) => `data-${l.key}`))
    for (const id of images.current.keys()) {
      if (!id.startsWith('data-') || wanted.has(id)) continue
      for (const x of [id, `${id}-near`]) { map.removeLayer(x); map.removeSource(x) }
      images.current.delete(id)
    }
    for (const l of layers) {
      const id = `data-${l.key}`
      if (!images.current.has(id)) {
        const pair = addPair(map, id, raster, 'risk')
        if (map.getZoom() >= NEAR) pair.near.frame = nearFrame(map, raster)
        images.current.set(id, pair)
      }
      setOpacity(map, id, l.opacity)
      drawPair(map, id, images.current.get(id)!, l.values, l.paint)
    }
  }, [map, raster, layers])

  useEffect(() => {
    if (!map) return
    for (const [key, data] of Object.entries(overlays)) {
      const id = `over-${key}`
      if (!data) {
        for (const x of [id, `${id}-fill`]) if (map.getLayer(x)) map.removeLayer(x)
        continue
      }
      if (!map.getSource(id)) map.addSource(id, { type: 'geojson', data })
      if (map.getLayer(id)) continue
      if (key === 'health') {
        map.addLayer({
          id, type: 'circle', source: id,
          paint: {
            'circle-radius': ['match', ['get', 'kind'], 'hospital', 5, 3.5], 'circle-color': ['match', ['get', 'kind'], 'hospital', '#17629a', '#ffffff'],
            'circle-stroke-color': ['match', ['get', 'kind'], 'hospital', '#ffffff', '#17629a'], 'circle-stroke-width': 1.5,
          },
        }, 'zone')
        continue
      }
      const st = OVERLAY_STYLE[key]
      if (key === 'landslides') map.addLayer({ id: `${id}-fill`, type: 'fill', source: id, paint: { 'fill-color': st.color, 'fill-opacity': 0.22 } }, 'zone')
      map.addLayer({ id, type: 'line', source: id, paint: { 'line-color': st.color, 'line-width': st.width, ...(key === 'municipalities' && { 'line-dasharray': [3, 2] }) } }, 'zone')
    }
  }, [map, overlays])

  useEffect(() => {
    if (!map || !top) return
    const markers = top.slice(0, 5).map((t, i) => {
      const el = document.createElement('button')
      el.type = 'button'
      el.className = 'nums grid size-6 place-items-center rounded-full bg-ink text-xs font-semibold text-white ring-2 ring-white'
      el.textContent = String(i + 1)
      el.title = `Punto crítico ${i + 1}: ${t.place}`
      el.setAttribute('aria-label', el.title)
      el.addEventListener('click', (e) => { e.stopPropagation(); set({ cell: t.cell }) })
      return new Marker({ element: el }).setLngLat(t.center).addTo(map)
    })
    return () => markers.forEach((m) => m.remove())
  }, [map, top, set])

  useEffect(() => {
    if (!map || !focus) return
    if (focus.box) map.fitBounds(focus.box, { padding: { top: 64, left: 50, right: 50, bottom: useApp.getState().tour ? 150 : 50 }, maxZoom: 14, duration: 900 })
    else if (focus.center) map.flyTo({ center: focus.center, zoom: Math.max(map.getZoom(), 12.5), duration: 900 })
  }, [map, focus])

  return (
    <div className="absolute inset-0 overflow-hidden">
      <div ref={box} className="!absolute inset-0" />
      <div ref={tip} role="status" className="pointer-events-none absolute left-0 top-0 z-10 max-w-64 whitespace-pre-line rounded-md bg-ink px-2.5 py-1.5 text-[13px] text-white opacity-0" />
    </div>
  )
}
