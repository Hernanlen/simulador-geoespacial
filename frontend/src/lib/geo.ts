import type { Envelope } from './types'

type Box = [number, number, number, number]
export function boxOf({ box }: { box: Envelope }): Box {
  const pts = box.type === 'Polygon' ? box.coordinates[0] : [box.coordinates as unknown as number[]]
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}
const middle = (z: { box: Envelope }) => { const b = boxOf(z); return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] }

/** Orden de visita: se empieza por el oeste y se sigue siempre a la zona más cercana. */
export function route<T extends { box: Envelope }>(zones: T[]): T[] {
  const left = zones.map((z) => ({ z, at: middle(z) })).sort((a, b) => a.at[0] - b.at[0])
  const out: typeof left = left.splice(0, 1)
  while (left.length) {
    const [x, y] = out.at(-1)!.at
    let best = 0
    left.forEach((c, i) => { if (Math.hypot(c.at[0] - x, c.at[1] - y) < Math.hypot(left[best].at[0] - x, left[best].at[1] - y)) best = i })
    out.push(...left.splice(best, 1))
  }
  return out.map((o) => o.z)
}
