import { create } from 'zustand'
import type { Hazard, LeverKey, Levers, Meta, Scenario, Zone } from './types'

export type Variable = 'index' | 'delta' | 'priority' | 'sd'
export type BaseMap = 'streets' | 'satellite'
export type CompareMode = 'off' | 'split' | 'diff'
export type DrawMode = 'polygon' | 'circle' | null
export type Dialog = 'method' | 'account' | 'saved' | 'alerts' | 'reports' | null
export type Leg = 'provincias' | 'ciudad' | 'alto' | 'municipios'

export interface Reference { label: string; year: number; levers: Partial<Levers> }

interface State {
  hazard: Hazard
  year: number
  levers: Partial<Levers>
  zone: Zone | null
  variable: Variable
  layers: Record<string, number>      // capa activa -> opacidad
  overlays: Record<string, boolean>
  riskOpacity: number
  base: BaseMap
  relief: boolean
  compare: CompareMode
  reference: Reference | null         // escenario A
  cell: number | null
  draw: DrawMode
  dialog: Dialog
  focus: { center?: [number, number]; box?: [number, number, number, number]; at: number } | null
  lana: boolean                       // conversación abierta
  aboard: boolean                     // la portada está a la vista, con Lana en el barco
  tour: { leg: Leg; step: number; playing: boolean } | null
  set: (p: Partial<State>) => void
  setLever: (k: LeverKey, v: number, neutral: number) => void
  load: (s: Scenario) => void
}

export const useApp = create<State>((set) => ({
  hazard: 'landslide', year: 2025, levers: {}, zone: null, variable: 'index',
  layers: {}, overlays: {}, riskOpacity: 0.75, base: 'streets', relief: false,
  compare: 'off', reference: null, cell: null, draw: null, dialog: null, focus: null, lana: false, aboard: true, tour: null,
  set: (p) => set(p),
  setLever: (k, v, neutral) => set((s) => {
    const levers = { ...s.levers }
    if (v === neutral) delete levers[k]
    else levers[k] = v
    return { levers }
  }),
  load: (s) => set({ hazard: s.hazard, year: s.year, levers: s.levers, zone: s.zone, cell: null }),
}))

/** Solo se envían las palancas que influyen en el riesgo elegido. */
export function relevantLevers(levers: Partial<Levers>, hazard: Hazard, meta: Meta): Partial<Levers> {
  return Object.fromEntries(Object.entries(levers).filter(([k, v]) => meta.relevant[hazard].includes(k as LeverKey) && v !== meta.levers[k as LeverKey].default))
}

// El escenario viaja en la dirección: copiar el enlace basta para compartirlo, sin cuenta.
export function encodeScenario(s: Scenario): string {
  const bytes = new TextEncoder().encode(JSON.stringify(s))
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
}
export function decodeScenario(text: string): Scenario | null {
  try {
    const bytes = Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), (c) => c.charCodeAt(0))
    const s = JSON.parse(new TextDecoder().decode(bytes)) as Scenario
    return ['landslide', 'drought', 'heat'].includes(s.hazard) && Number.isInteger(s.year) && typeof s.levers === 'object' ? s : null
  } catch {
    return null
  }
}
