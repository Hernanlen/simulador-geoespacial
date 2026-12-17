import { create } from 'zustand'
import { chatStream } from './api'
import { boxOf } from './geo'
import { openPanel } from './panel'
import { relevantLevers, useApp } from './store'
import type { ChatEvent, Hazard, Meta, RankRow, Scenario, Source } from './types'

export type Part =
  | { kind: 'text'; text: string; source: Source }
  | { kind: 'warning'; text: string }
  | { kind: 'ranking'; hazard: Hazard; title: string; rows: RankRow[] }
  | { kind: 'report'; full: boolean; situation?: string; scenario: Scenario }
  | { kind: 'loaded'; before: Scenario }
export interface Message { id: number; from: 'me' | 'lana'; parts: Part[]; ask: string[]; status?: string }

interface Chat {
  messages: Message[]
  busy: boolean
  talking: boolean
  abort: AbortController | null
  clear: () => void
  send: (text: string, meta: Meta) => Promise<void>
}

export const scenarioNow = (meta: Meta): Scenario => {
  const { hazard, year, levers, zone } = useApp.getState()
  return { hazard, year, levers: relevantLevers(levers, hazard, meta), zone }
}

let serial = 0
let quiet: ReturnType<typeof setTimeout>

export const useChat = create<Chat>((set, get) => ({
  messages: [], busy: false, talking: false, abort: null,
  clear: () => { get().abort?.abort(); set({ messages: [], busy: false, talking: false }) },
  send: async (text, meta) => {
    get().abort?.abort()
    const abort = new AbortController()
    const id = ++serial
    set((s) => ({
      abort, busy: true, messages: [...s.messages, { id: ++serial, from: 'me', parts: [{ kind: 'text', text, source: 'guia' }], ask: [] }, { id, from: 'lana', parts: [], ask: [] }],
    }))
    const edit = (f: (m: Message) => Message) => set((s) => ({ messages: s.messages.map((m) => (m.id === id ? f(m) : m)) }))
    const push = (part: Part) => edit((m) => ({ ...m, status: undefined, parts: [...m.parts, part] }))

    const on = (e: ChatEvent) => {
      if (e.type === 'text') {
        set({ talking: true })
        clearTimeout(quiet)
        quiet = setTimeout(() => set({ talking: false }), 1600)
        edit((m) => {
          const last = m.parts.at(-1)
          // La IA local llega palabra por palabra; el resto, por párrafos.
          const parts: Part[] = e.source === 'ia' && last?.kind === 'text' && last.source === 'ia'
            ? [...m.parts.slice(0, -1), { ...last, text: last.text + e.text }] : [...m.parts, { kind: 'text', text: e.text, source: e.source }]
          return { ...m, status: undefined, parts }
        })
      } else if (e.type === 'status') edit((m) => ({ ...m, status: e.text }))
      else if (e.type === 'warning') push({ kind: 'warning', text: e.text })
      else if (e.type === 'ranking') push({ kind: 'ranking', hazard: e.hazard, title: e.title, rows: e.rows })
      else if (e.type === 'done') edit((m) => ({ ...m, ask: e.ask }))
      else if (e.name === 'tour') { useApp.getState().set({ tour: { leg: 'provincias', step: 0, playing: true } }); openPanel() }
      else if (e.name === 'report') push({ kind: 'report', full: e.full, situation: e.situation, scenario: scenarioNow(meta) })
      else {
        const app = useApp.getState(), before = scenarioNow(meta)
        app.set({
          hazard: e.hazard, year: e.year, levers: e.levers, zone: e.zone === 'keep' ? app.zone : e.zone, cell: null, tour: null,
          ...(e.box ? { focus: { box: boxOf({ box: e.box }), at: Date.now() } } : e.zone === null && app.zone ? { focus: { box: meta.region.bbox, at: Date.now() } } : {}),
        })
        if (JSON.stringify(before) !== JSON.stringify(scenarioNow(meta))) push({ kind: 'loaded', before })
      }
    }
    try {
      await chatStream(text, scenarioNow(meta), on, abort.signal)
    } catch (e) {
      if (!abort.signal.aborted) push({ kind: 'warning', text: (e as Error).message })
    } finally {
      if (get().abort === abort) set({ busy: false })
      edit((m) => ({ ...m, status: undefined }))
    }
  },
}))
