import type { Polygon } from 'geojson'
import type { Region } from './types'

/** Transversa de Mercator (serie de Krüger, WGS84). Error de milímetros dentro de la zona UTM. */
function utm(epsg: number) {
  const zone = epsg % 100, south = Math.floor(epsg / 100) === 327
  const f = 1 / 298.257223563, n = f / (2 - f), n2 = n * n, n3 = n2 * n
  const k = 0.9996 * (6378137 / (1 + n)) * (1 + n2 / 4 + (n2 * n2) / 64)
  const a = [n / 2 - (2 * n2) / 3 + (5 * n3) / 16, (13 * n2) / 48 - (3 * n3) / 5, (61 * n3) / 240]
  const b = [n / 2 - (2 * n2) / 3 + (37 * n3) / 96, n2 / 48 + n3 / 15, (17 * n3) / 480]
  const d = [2 * n - (2 * n2) / 3 - 2 * n3, (7 * n2) / 3 - (8 * n3) / 5, (56 * n3) / 15]
  const lon0 = ((zone * 6 - 183) * Math.PI) / 180, north0 = south ? 1e7 : 0, e = (2 * Math.sqrt(n)) / (1 + n)
  return {
    forward(lng: number, lat: number): [number, number] {
      const s = Math.sin((lat * Math.PI) / 180), dl = (lng * Math.PI) / 180 - lon0
      const t = Math.sinh(Math.atanh(s) - e * Math.atanh(e * s))
      const x = Math.atan2(t, Math.cos(dl)), y = Math.atanh(Math.sin(dl) / Math.hypot(1, t))
      let E = y, N = x
      a.forEach((c, i) => { const j = 2 * (i + 1); E += c * Math.cos(j * x) * Math.sinh(j * y); N += c * Math.sin(j * x) * Math.cosh(j * y) })
      return [500_000 + k * E, north0 + k * N]
    },
    inverse(E: number, N: number): [number, number] {
      const x = (N - north0) / k, y = (E - 500_000) / k
      let xi = x, eta = y
      b.forEach((c, i) => { const j = 2 * (i + 1); xi -= c * Math.sin(j * x) * Math.cosh(j * y); eta -= c * Math.cos(j * x) * Math.sinh(j * y) })
      const chi = Math.asin(Math.sin(xi) / Math.cosh(eta))
      const lat = d.reduce((v, c, i) => v + c * Math.sin(2 * (i + 1) * chi), chi)
      return [((lon0 + Math.atan2(Math.sinh(eta), Math.cos(xi))) * 180) / Math.PI, (lat * 180) / Math.PI]
    },
  }
}

const mercY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const unmercY = (y: number) => ((2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180) / Math.PI

type Bounds = [number, number, number, number]

/** Imagen en Mercator con la celda que cae en cada píxel (−1 si no hay ninguna). */
export interface Frame {
  width: number
  height: number
  /** Esquinas en el orden que pide MapLibre: no, ne, se, so. */
  corners: [[number, number], [number, number], [number, number], [number, number]]
  index: Int32Array
}

export interface Raster {
  /** Toda la región, con poco detalle. */
  whole: Frame
  /** Solo un encuadre (oeste, sur, este, norte), con unos `px` píxeles por celda. */
  frame: (b: Bounds, px: number) => Frame
  cellAt: (lng: number, lat: number) => number
  polygon: (cell: number) => Polygon
}

const STEP = 16 // cada cuántos píxeles se calcula la proyección exacta; entre medias se interpola

/**
 * La rejilla está en UTM y el mapa en Mercator. Se calcula una vez qué celda toca cada píxel y
 * después pintar un resultado nuevo es solo buscar colores: rápido aunque haya medio millón de celdas.
 */
export function buildRaster(r: Region): Raster {
  const { forward, inverse } = utm(r.epsg)
  // `runs` alterna huecos y celdas seguidas: de ahí sale qué celda ocupa cada lugar de la rejilla.
  const slot = new Int32Array(r.rows * r.cols).fill(-1), position = new Int32Array(r.cells)
  for (let i = 0, at = 0, cell = 0; i < r.runs.length; i += 2) {
    at += r.runs[i]
    for (let k = 0; k < r.runs[i + 1]; k++) { position[cell] = at; slot[at++] = cell++ }
  }
  const x1 = r.x0 + r.cols * r.cell_m, y0 = r.y1 - r.rows * r.cell_m
  const edge: [number, number][] = []
  for (let i = 0; i <= 20; i++) {
    const x = r.x0 + ((x1 - r.x0) * i) / 20, y = y0 + ((r.y1 - y0) * i) / 20
    edge.push(inverse(x, y0), inverse(x, r.y1), inverse(r.x0, y), inverse(x1, y))
  }
  const lngs = edge.map((p) => p[0]), lats = edge.map((p) => p[1])
  const all: Bounds = [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)]
  const perDegree = r.cols / (all[2] - all[0]) // celdas por grado de longitud, aproximadas

  function frame(b: Bounds, px: number): Frame {
    const w = Math.max(b[0], all[0]), e = Math.min(b[2], all[2])
    const top = mercY(Math.min(b[3], all[3])), bottom = mercY(Math.max(b[1], all[1]))
    const width = Math.min(2400, Math.max(1, Math.round((e - w) * perDegree * px)))
    const height = Math.max(1, Math.round((width * (top - bottom)) / (((e - w) * Math.PI) / 180)))
    const nx = Math.ceil(width / STEP) + 1, ny = Math.ceil(height / STEP) + 1
    const col = new Float64Array(nx * ny), row = new Float64Array(nx * ny)
    for (let j = 0; j < ny; j++) {
      const lat = unmercY(top - ((top - bottom) * (j * STEP + 0.5)) / height)
      for (let i = 0; i < nx; i++) {
        const [E, N] = forward(w + ((e - w) * (i * STEP + 0.5)) / width, lat)
        col[j * nx + i] = (E - r.x0) / r.cell_m
        row[j * nx + i] = (r.y1 - N) / r.cell_m
      }
    }
    const index = new Int32Array(width * height)
    for (let y = 0, p = 0; y < height; y++) {
      const j = Math.floor(y / STEP), v = y / STEP - j
      for (let x = 0; x < width; x++, p++) {
        const i = Math.floor(x / STEP), u = x / STEP - i, q = j * nx + i
        const mix = (a: Float64Array) => (a[q] * (1 - u) + a[q + 1] * u) * (1 - v) + (a[q + nx] * (1 - u) + a[q + nx + 1] * u) * v
        const c = Math.floor(mix(col)), l = Math.floor(mix(row))
        index[p] = c >= 0 && c < r.cols && l >= 0 && l < r.rows ? slot[l * r.cols + c] : -1
      }
    }
    const n = unmercY(top), s = unmercY(bottom)
    return { width, height, index, corners: [[w, n], [e, n], [e, s], [w, s]] }
  }

  return {
    whole: frame(all, 2), frame,
    cellAt(lng, lat) {
      const [E, N] = forward(lng, lat)
      const c = Math.floor((E - r.x0) / r.cell_m), l = Math.floor((r.y1 - N) / r.cell_m)
      return c >= 0 && c < r.cols && l >= 0 && l < r.rows ? slot[l * r.cols + c] : -1
    },
    polygon(cell) {
      const c = position[cell] % r.cols, l = Math.floor(position[cell] / r.cols)
      const at = (i: number, j: number) => inverse(r.x0 + (c + i) * r.cell_m, r.y1 - (l + j) * r.cell_m)
      return { type: 'Polygon', coordinates: [[at(0, 0), at(1, 0), at(1, 1), at(0, 1), at(0, 0)]] }
    },
  }
}
