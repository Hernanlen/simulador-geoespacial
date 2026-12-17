import type { CellValues, ChatEvent, Packed, Scenario, Simulation, Zone } from './types'

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

async function fail(r: Response): Promise<never> {
  let message = `Error ${r.status}`
  try {
    const { detail } = await r.json()
    message = typeof detail === 'string' ? detail : (detail?.[0]?.msg ?? message).replace(/^Value error, /, '')
  } catch {
    if (r.status >= 500) message = 'No hay conexión con el servidor. Comprueba que la API esté en marcha.'
  }
  throw new ApiError(message, r.status)
}

export async function api<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  let r: Response
  try {
    r = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('No hay conexión con el servidor. Comprueba que la API esté en marcha.', 0)
  }
  if (!r.ok) return fail(r)
  return r.status === 204 ? (undefined as T) : r.json()
}

/** Lo que espera la API: sin el nombre de la zona, que solo sirve para mostrarlo. */
export function payload(s: Scenario) {
  const z = s.zone
  const zone = !z ? null
    : z.type === 'place' ? { type: z.type, id: z.id }
    : z.type === 'circle' ? { type: z.type, center: z.center, radius_m: Math.round(z.radius_m) }
    : { type: z.type, geometry: z.geometry }
  return { hazard: s.hazard, year: s.year, levers: s.levers, zone }
}

async function saveFile(path: string, body: unknown, fallback: string) {
  const r = await fetch(`/api${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) return fail(r)
  const name = r.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] ?? fallback
  const url = URL.createObjectURL(await r.blob())
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export const download = (format: 'pdf' | 'csv' | 'geojson', s: Scenario, situation?: string) =>
  saveFile(`/export/${format}${situation ? `?situacion=${situation}` : ''}`, payload(s), `informe.${format}`)

/** Un solo PDF con los tres riesgos y las seis situaciones de la zona. */
export const downloadFull = (year: number, zone: Zone | null) =>
  saveFile('/export/pdf-completo', { year, zone: payload({ hazard: 'landslide', year, levers: {}, zone }).zone }, 'informe.pdf')

export function unpack(p: Packed): CellValues {
  const text = atob(p.b64), out = new Float32Array(text.length / 2)
  // Enteros de 16 bits con signo, primero el byte bajo.
  for (let i = 0; i < out.length; i++) out[i] = (((text.charCodeAt(2 * i + 1) << 24) >> 16) | text.charCodeAt(2 * i)) / p.scale
  return out
}

export async function simulate(s: Scenario): Promise<Simulation> {
  const r = await api<Simulation<Packed>>('/simulate', payload(s))
  const v = r.values
  return { ...r, values: { index: unpack(v.index), delta: unpack(v.delta), priority: unpack(v.priority), sd: unpack(v.sd) } }
}

/** Respuesta por partes (SSE). */
async function stream<E>(path: string, body: unknown, onEvent: (e: E) => void, signal: AbortSignal) {
  const r = await fetch(`/api${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })
  if (!r.ok || !r.body) return fail(r)
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    const events = buffer.split('\n\n')
    buffer = events.pop()!
    for (const e of events) if (e.startsWith('data: ')) onEvent(JSON.parse(e.slice(6)))
  }
}

export type ExplainEvent =
  | { type: 'text'; text: string }
  | { type: 'done'; model: string; unsupported: string[] }
  | { type: 'error'; message: string }

export const explainStream = (s: Scenario, onEvent: (e: ExplainEvent) => void, signal: AbortSignal) =>
  stream('/ai/explain', payload(s), onEvent, signal)
export const chatStream = (text: string, s: Scenario, onEvent: (e: ChatEvent) => void, signal: AbortSignal) =>
  stream('/ai/chat', { text, scenario: payload(s) }, onEvent, signal)
