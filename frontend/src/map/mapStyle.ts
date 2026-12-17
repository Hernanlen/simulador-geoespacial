import { Map as MapLibre, type MapOptions, type StyleSpecification, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'

setWorkerUrl(workerUrl)

const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
// Fondo mínimo si el servicio de mapas no responde: la simulación sigue siendo utilizable.
const FALLBACK: StyleSpecification = {
  version: 8, sources: {}, glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#e9edf0' } }],
}

let style: Promise<StyleSpecification> | null = null
const loadStyle = () => (style ??= fetch(STYLE_URL, { signal: AbortSignal.timeout(6000) }).then((r) => (r.ok ? r.json() : FALLBACK)).catch(() => FALLBACK))

/** Capa del mapa base ante la que se insertan los datos: debajo de calles y etiquetas. */
export const anchorLayer = (m: MapLibre) =>
  m.getStyle().layers.find((l) => ('source-layer' in l && l['source-layer'] === 'transportation') || l.type === 'symbol')?.id

export async function createMap(container: HTMLElement, options: Partial<MapOptions>): Promise<MapLibre> {
  const map = new MapLibre({
    container, style: structuredClone(await loadStyle()), attributionControl: { compact: true }, maxPitch: 75, ...options,
  })
  // No se espera a 'load': con una red lenta, las teselas del fondo retrasarían los datos propios.
  await map.once('style.load')
  map.addSource('satellite', {
    type: 'raster', tileSize: 256, maxzoom: 15,
    tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg'],
    attribution: '<a href="https://s2maps.eu">Sentinel-2 cloudless 2024, EOX</a> (CC BY-NC-SA 4.0)',
  })
  map.addSource('dem', {
    type: 'raster-dem', encoding: 'terrarium', tileSize: 256, maxzoom: 14,
    tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'],
    attribution: '<a href="https://registry.opendata.aws/terrain-tiles/">Terrain Tiles</a>',
  })
  const before = anchorLayer(map)
  map.addLayer({ id: 'satellite', type: 'raster', source: 'satellite', layout: { visibility: 'none' } }, before)
  map.addLayer({
    id: 'hillshade', type: 'hillshade', source: 'dem',
    paint: { 'hillshade-exaggeration': 0.35, 'hillshade-shadow-color': '#4a5a68', 'hillshade-highlight-color': '#ffffff' },
  }, before)
  return map
}
