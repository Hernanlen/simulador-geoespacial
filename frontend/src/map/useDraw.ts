import type { GeoJSONSource, Map as MapLibre, MapMouseEvent } from 'maplibre-gl'
import { useEffect } from 'react'
import { useApp } from '../lib/store'

type P = [number, number]
const R = 6_371_000

export function distance(a: P, b: P): number {
  const rad = Math.PI / 180
  const dLat = (b[1] - a[1]) * rad, dLon = (b[0] - a[0]) * rad
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}

export function circleRing(c: P, r: number): P[] {
  const dLat = (r / R) * (180 / Math.PI), dLon = dLat / Math.cos((c[1] * Math.PI) / 180)
  return Array.from({ length: 65 }, (_, i) => {
    const a = (i / 64) * 2 * Math.PI
    return [c[0] + dLon * Math.cos(a), c[1] + dLat * Math.sin(a)]
  })
}

/** Dibujo de zona: polígono por clics o círculo por centro y radio. Esc cancela. */
export function useDraw(map: MapLibre | null) {
  const mode = useApp((s) => s.draw)
  const set = useApp((s) => s.set)

  useEffect(() => {
    if (!map || !mode) return
    let points: P[] = []
    const canvas = map.getCanvas()
    const source = () => map.getSource<GeoJSONSource>('draft')
    const paint = (line: P[], fill: P[] | null) => source()?.setData({
      type: 'FeatureCollection',
      features: [
        ...(fill && fill.length > 3 ? [{ type: 'Feature' as const, properties: {}, geometry: { type: 'Polygon' as const, coordinates: [fill] } }] : []),
        ...(line.length > 1 ? [{ type: 'Feature' as const, properties: {}, geometry: { type: 'LineString' as const, coordinates: line } }] : []),
        ...points.map((p) => ({ type: 'Feature' as const, properties: {}, geometry: { type: 'Point' as const, coordinates: p } })),
      ],
    })
    const finish = () => {
      if (points.length < 3) return
      set({ zone: { type: 'geometry', geometry: { type: 'Polygon', coordinates: [[...points, points[0]]] } }, draw: null, cell: null })
    }
    const click = (e: MapMouseEvent) => {
      const p: P = [e.lngLat.lng, e.lngLat.lat]
      if (mode === 'circle') {
        if (!points.length) points = [p]
        else set({ zone: { type: 'circle', center: points[0], radius_m: Math.min(Math.max(distance(points[0], p), 300), 40_000) }, draw: null, cell: null })
        return
      }
      const first = points[0] && map.project(points[0])
      if (points.length > 2 && first.dist(e.point) < 12) return finish()
      points = [...points, p]
      paint(points, null)
    }
    const move = (e: MapMouseEvent) => {
      if (!points.length) return
      const p: P = [e.lngLat.lng, e.lngLat.lat]
      if (mode === 'circle') {
        const ring = circleRing(points[0], distance(points[0], p))
        paint(ring, ring)
      } else paint([...points, p], points.length > 1 ? [...points, p, points[0]] : null)
    }
    const double = (e: MapMouseEvent) => {
      e.preventDefault()
      points = points.slice(0, -1) // el doble clic ya añadió dos puntos iguales
      finish()
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') set({ draw: null })
      if (e.key === 'Enter' && mode === 'polygon') finish()
    }
    canvas.style.cursor = 'crosshair'
    map.on('click', click)
    map.on('mousemove', move)
    map.on('dblclick', double)
    window.addEventListener('keydown', key)
    return () => {
      canvas.style.cursor = ''
      map.off('click', click)
      map.off('mousemove', move)
      map.off('dblclick', double)
      window.removeEventListener('keydown', key)
      source()?.setData({ type: 'FeatureCollection', features: [] })
    }
  }, [map, mode, set])
}
