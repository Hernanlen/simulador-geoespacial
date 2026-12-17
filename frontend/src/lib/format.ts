import type { LeverKey } from './types'

const cache = new Map<number, Intl.NumberFormat>()
export function num(v: number, digits = 0): string {
  if (!cache.has(digits)) {
    cache.set(digits, new Intl.NumberFormat('es-BO', { minimumFractionDigits: digits, maximumFractionDigits: digits }))
  }
  const s = cache.get(digits)!.format(v)
  return (/^-0([,.]0*)?$/.test(s) ? s.slice(1) : s).replace('-', '−')
}

export const signed = (v: number, digits = 1) => (num(v, digits).match(/^0(,0*)?$/) ? '0' : v > 0 ? `+${num(v, digits)}` : num(v, digits))

/** Superficie: con un decimal cuando es pequeña, para no mostrar «0 km²» donde sí hay algo. */
export const km2 = (v: number) => num(v, v > 0 && v < 10 ? 1 : 0)

/** Personas: se redondea, porque la población es una estimación modelada. */
export const people = (v: number) => (v >= 1_000_000 ? `${num(v / 1_000_000, 2)} M` : num(v >= 10_000 ? Math.round(v / 1000) * 1000 : Math.round(v / 100) * 100))

export const UNIT: Record<LeverKey, string> = {
  precip_pct: '%', duration_days: 'días', temp_delta: '°C', veg_pct: '%', urban_pct: '%', road_speed_pct: '%',
}
export const leverText = (k: LeverKey, v: number) =>
  k === 'duration_days' ? `${v} ${v === 1 ? 'día' : 'días'}` : `${v > 0 ? '+' : ''}${num(v, Number.isInteger(v) ? 0 : 1)} ${UNIT[k]}`

export const dateText = (iso: string) => new Date(iso).toLocaleDateString('es-BO', { day: 'numeric', month: 'short', year: 'numeric' })
