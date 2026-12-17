import type { Geometry } from 'geojson'

export type Hazard = 'landslide' | 'drought' | 'heat'
export type LeverKey = 'precip_pct' | 'duration_days' | 'temp_delta' | 'veg_pct' | 'urban_pct' | 'road_speed_pct'
export type Levers = Record<LeverKey, number>

export type Zone =
  | { type: 'place'; id: number; name: string }
  | { type: 'circle'; center: [number, number]; radius_m: number }
  | { type: 'geometry'; geometry: Geometry; name?: string }

export interface Scenario {
  hazard: Hazard
  year: number
  levers: Partial<Levers>
  zone: Zone | null
}

export interface Part { key: string; label: string; points: number }
export interface LevelRow { level: number; km2: number; population: number }
export interface History {
  years: number[]
  values: number[]
  trend: { per_decade: number; p_value: number; significant: boolean }
}

export interface CellBrief {
  cell: number
  place: string
  municipality: string
  center: [number, number]
  index: number
  delta: number
  priority: number
  level: number
  population: number
  hospital_min: number
  factors: Part[]
}

export interface Summary {
  zone: { name: string; cells: number; km2: number; outline: Geometry | null }
  index: { base: number; scenario: number; range: [number, number]; max: number; sd: number }
  high_km2: { base: number; scenario: number; range: [number, number] }
  population: { total: number; high_base: number; high: number }
  levels: { labels: string[]; base: LevelRow[]; scenario: LevelRow[] }
  factors: Part[]
  effects: Part[]
  history: History
  top: CellBrief[]
  confidence: { level: 'Alta' | 'Media' | 'Baja'; reasons: string[] }
}

export interface Provenance {
  run_id: string
  dataset_version: string
  model_version: string
  result_hash: string
}

/** Vector por celda en base64 (enteros de 16 bits divididos por `scale`). */
export interface Packed { b64: string; scale: number }
export type CellValues = Float32Array // NaN donde no hay dato

export interface Simulation<V = CellValues> {
  summary: Summary
  narrative: string[]
  provenance: Provenance
  values: { index: V; delta: V; priority: V; sd: V }
}

export interface CellDetail extends CellBrief {
  base: number
  sd: number
  in_zone: boolean
  effects: Part[]
  conditions: {
    elevation: number; slope: number; landcover: string; geology: string | null; rain_event_mm: number
    ppt_year: number; tmax: number; veg_pct: number; built_pct: number
  }
  history: History
}

export interface LayerMeta { label: string; group: string; unit: string; domain: [number, number]; ramp: string; yearly?: boolean; open?: boolean }
export interface Validation {
  hazard: Hazard; reference: string; metric: string; value: number; interval?: [number, number]
  baseline?: { label: string; value: number }; note: string
}
export interface SourceMeta {
  key: string; name: string; provider: string; url: string; license: string; version: string
  resolution: string; period: string; notes: string; retrieved_at: string; sha256: string
}
export interface AlertVariable { label: string; unit: string; min: number; max: number; default: number }

export interface Region {
  name: string; years: number[]; bbox: [number, number, number, number]; center: [number, number]
  rows: number; cols: number; cell_m: number; x0: number; y1: number; epsg: number; cells: number
  /** Pares [huecos, celdas seguidas] que dicen qué lugares de la rejilla tienen datos. */
  runs: number[]
}
export interface Situation { hazard: Hazard; title: string; text: string; levers: Partial<Levers> }
export interface SituationRow {
  key: string; hazard: Hazard; base: number; scenario: number; range: [number, number]; level: string
  high_km2: number; high_km2_base: number; people: number; people_base: number; confidence: string; top: string | null; run_id: string
}
export interface SituationBoard { zone: { name: string; km2: number }; year: number; rows: SituationRow[] }
export type Envelope = { type: string; coordinates: number[][][] }
export type ZoneKind = 'provincia' | 'municipio' | 'macrodistrito' | 'distrito' | 'zona'
export interface ZoneRow { id: number; name: string; kind: ZoneKind; box: Envelope; km2: number; population: number; index: Record<Hazard, number> }

export interface Meta {
  region: Region
  dataset_version: string
  model_version: string
  hazards: Record<Hazard, { label: string; weights: Record<string, number>; factors: Record<string, string> }>
  levers: Record<LeverKey, { label: string; min: number; max: number; default: number }>
  relevant: Record<Hazard, LeverKey[]>
  layers: Record<string, LayerMeta>
  overlays: Record<string, string>
  alert_variables: Record<string, AlertVariable>
  situations: Record<string, Situation>
  sources: SourceMeta[]
  validation: Validation[]
}

export type Source = 'calculo' | 'guia' | 'ia'
export interface RankRow { id: number; name: string; kind: ZoneKind; index: number; box: Envelope }
/** Lo que envía `/ai/chat`, por partes. */
export type ChatEvent =
  | { type: 'text'; text: string; source: Source }
  | { type: 'status'; text: string }
  | { type: 'warning'; text: string }
  | { type: 'ranking'; hazard: Hazard; title: string; rows: RankRow[] }
  | { type: 'action'; name: 'load'; hazard: Hazard; year: number; levers: Partial<Levers>; zone: Zone | 'keep' | null; box?: Envelope | null }
  | { type: 'action'; name: 'report'; full: boolean; situation?: string }
  | { type: 'action'; name: 'tour' }
  | { type: 'done'; ask: string[] }

export interface User { id: number; email: string; name: string }
export interface SavedScenario {
  id: number; name: string; params: Scenario; share_id: string | null; run_id: string; created_at: string
  dataset_version: string; index: number
}
export interface Alert { id: number; variable: string; threshold: number; last_value: number | null; checked_at: string | null; firing: boolean }
export interface Area { id: number; name: string; geometry: Geometry; alerts: Alert[] }
export interface Notification { id: number; message: string; created_at: string; read_at: string | null }
