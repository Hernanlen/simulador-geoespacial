export const LEVEL_COLORS = ['#f8e3d8', '#eba787', '#d06a41', '#a03c1e', '#5f1a0c']
export const DIVERGING = { less: '#257de0', mid: '#e9ebec', more: '#dc3c3d' }

/** Una escala de un solo tono por tema, de claro (poco) a oscuro (mucho). */
export const RAMPS: Record<string, string[]> = {
  terrain: ['#eef1ec', '#bccabc', '#8ba191', '#5d7467', '#34463d'],
  ochre: ['#fbefd2', '#ecc878', '#cf9a35', '#97691a', '#573a0b'],
  ochre_inv: ['#573a0b', '#97691a', '#cf9a35', '#ecc878', '#fbefd2'],
  green: ['#eff6e6', '#bcdb9f', '#7db95f', '#3f8a37', '#1a5422'],
  violet: ['#f2eefc', '#cdbff2', '#9f87e2', '#6a4ce2', '#3b2596'],
  blue: ['#e6f0fc', '#a9cdf6', '#5fa3ee', '#2370cd', '#0e3d7e'],
  heat: ['#fdeee2', '#f8c19b', '#ee8a50', '#c2532d', '#6f2410'],
  mono: ['#f1f3f5', '#c8cfd6', '#95a1ac', '#5f6d7a', '#2c3843'],
}

export type Paint = { kind: 'levels' } | { kind: 'diff'; limit: number } | { kind: 'ramp'; ramp: string; domain: [number, number] }

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))

/** Función valor -> color, como entero ABGR listo para escribir en una imagen. */
export function painter(paint: Paint): (v: number) => number {
  const pack = (c: number[]) => ((255 << 24) | (c[2] << 16) | (c[1] << 8) | c[0]) >>> 0
  if (paint.kind === 'levels') {
    const c = LEVEL_COLORS.map((h) => pack(rgb(h)))
    return (v) => (v >= 80 ? c[4] : v >= 60 ? c[3] : v >= 40 ? c[2] : v >= 20 ? c[1] : c[0])
  }
  const [stops, lo, hi] = paint.kind === 'diff' ? [[DIVERGING.less, DIVERGING.mid, DIVERGING.more], -paint.limit, paint.limit]
    : [RAMPS[paint.ramp] ?? RAMPS.mono, ...paint.domain]
  const colors = stops.map(rgb)
  const table = Uint32Array.from({ length: 256 }, (_, i) => {
    const t = (i / 255) * (colors.length - 1), k = Math.min(Math.floor(t), colors.length - 2)
    return pack(colors[k].map((a, j) => Math.round(a + (colors[k + 1][j] - a) * (t - k))))
  })
  return (v) => table[Math.max(0, Math.min(255, Math.round(((v - lo) / (hi - lo)) * 255)))]
}

/** Límite simétrico y redondo para la escala de cambios. */
export function diffLimit(values: Float32Array | undefined): number {
  let max = 0
  for (const v of values ?? []) if (Math.abs(v) > max) max = Math.abs(v)
  return [2, 5, 10, 15, 20, 30, 50, 100].find((x) => max <= x) ?? 100
}
