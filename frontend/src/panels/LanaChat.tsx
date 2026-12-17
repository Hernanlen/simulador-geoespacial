import { ArrowUp, Eraser, Square, Undo2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { ReportButton } from '../home/SituationBoard'
import { download, downloadFull } from '../lib/api'
import { LEVEL_COLORS } from '../lib/colors'
import { num } from '../lib/format'
import { boxOf } from '../lib/geo'
import { type Part, useChat } from '../lib/lana'
import { openPanel } from '../lib/panel'
import { useMetaData } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Source } from '../lib/types'
import { Lana, type Mood } from '../ui/Lana'
import { Button, Note, cx } from '../ui/controls'
import { HazardFlag } from '../ui/flags'

const ORIGIN: Record<Source, string> = { calculo: 'Sale del cálculo', guia: 'De la guía', ia: 'IA local: puede equivocarse' }
const START = ['Aumenta la lluvia 40 % en Cotahuma', '¿Qué provincia tiene más sequía?', '¿Por qué hay riesgo en Palca?', 'Simula una ola de calor en El Alto', 'Llévame de recorrido']

/** Botón flotante con la ovejita y, al abrirlo, la conversación. `docked` la pone sobre la columna izquierda. */
export function LanaDock({ docked }: { docked: boolean }) {
  const { lana, draw, aboard, set } = useApp()
  const { busy, talking, messages } = useChat()
  const [happy, setHappy] = useState(false)
  const mood: Mood = happy ? 'happy' : talking ? 'talking' : busy ? 'thinking' : 'idle'
  useEffect(() => {
    if (!happy) return
    const t = setTimeout(() => setHappy(false), 850)
    return () => clearTimeout(t)
  }, [happy])
  const side = docked ? 'right-3 lg:left-1.5 lg:right-auto' : 'right-3 sm:right-5'
  if (lana) return <Conversation side={side} docked={docked} mood={mood} onPet={() => setHappy(true)} />
  if (draw || (aboard && !docked)) return null
  return (
    <button type="button" onClick={() => { set({ lana: true }); setHappy(true) }} aria-label="Preguntarle a Lana, la ovejita guía"
      className={cx('group fixed z-40 flex items-end', side, docked ? 'bottom-3 lg:bottom-1 lg:w-[18rem]' : 'bottom-16')}>
      <Lana mood={mood} className={cx('drop-shadow-[0_4px_8px_rgb(11_28_48/.35)] transition-transform group-hover:-translate-y-1', docked ? 'h-20 w-17' : 'h-20 w-17 sm:h-25 sm:w-21')} />
      <span className={cx('mb-7 -ml-1 rounded-2xl rounded-bl-sm bg-surface px-3.5 py-2 text-left text-[13.5px] font-medium shadow-[0_6px_22px_rgb(11_28_48/.25)] ring-1 ring-line group-hover:text-accent', docked ? 'hidden lg:mb-4 lg:block lg:flex-1' : 'lana-hint order-first mr-1 rounded-bl-2xl rounded-br-sm max-sm:hidden')}>
        {messages.length ? 'Sigamos conversando' : docked ? 'Pregúntame o pídeme una simulación' : '¿Te ayudo? Soy Lana'}
      </span>
    </button>
  )
}

function Conversation({ side, docked, mood, onPet }: { side: string; docked: boolean; mood: Mood; onPet: () => void }) {
  const meta = useMetaData()
  const set = useApp((s) => s.set)
  const { messages, busy, send, clear, abort } = useChat()
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { input.current?.focus({ preventScroll: true }) }, [])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }) }, [messages])
  const ask = (t: string) => {
    if (t.trim().length < 2) return
    setText('')
    void send(t.trim(), meta)
  }
  const close = () => set({ lana: false })
  const last = messages.at(-1)
  return (
    <section aria-label="Conversación con Lana" onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close() } }}
      className={cx('fixed z-40 flex w-[min(23.5rem,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-2xl bg-surface shadow-[0_16px_50px_rgb(11_28_48/.38)] ring-1 ring-line', side,
        docked ? 'bottom-3 h-[min(38rem,62dvh)] lg:bottom-1.5 lg:h-[calc(100dvh-7.25rem)] lg:w-[18.75rem]' : 'bottom-16 h-[min(38rem,calc(100dvh-8.5rem))]')}>
      <header className="relative flex h-18 shrink-0 items-end gap-2 bg-lake pl-2 pr-2 text-white">
        <button type="button" onClick={onPet} aria-label="Acariciar a Lana" className="-mb-2"><Lana width={66} height={78} mood={mood} /></button>
        <div className="flex-1 pb-3"><p className="display text-[18px] font-semibold leading-tight">Lana</p><p className="text-[13px] text-white/85">{busy ? (mood === 'talking' ? 'Te cuento' : 'Rumiando la respuesta') : 'Tu ovejita guía'}</p></div>
        <div className="flex pb-4">
          {messages.length > 0 && <Button tone="ghost" className="w-8 px-0 !text-white/85 hover:!bg-white/15" aria-label="Borrar la conversación" title="Borrar la conversación" onClick={clear}><Eraser size={16} /></Button>}
          <Button tone="ghost" className="w-8 px-0 !text-white/85 hover:!bg-white/15" aria-label="Cerrar la conversación" onClick={close}><X size={17} /></Button>
        </div>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto bg-plane px-3.5 py-4" aria-live="polite">
        {!messages.length && (
          <div>
            <p className="rounded-2xl rounded-tl-sm bg-surface px-3.5 py-2.5 text-[14px] leading-relaxed ring-1 ring-line">Beee… ¡hola! Puedo simular una situación, comparar zonas, explicarte un resultado o prepararte el informe. ¿Por dónde empezamos?</p>
            <ul className="mt-3 flex flex-col items-start gap-1.5">{START.map((s) => <li key={s}><Chip onClick={() => ask(s)}>{s}</Chip></li>)}</ul>
          </div>
        )}
        {messages.map((m) => m.from === 'me'
          ? <p key={m.id} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-accent px-3.5 py-2 text-[14px] text-white">{m.parts[0].kind === 'text' && m.parts[0].text}</p>
          : (
            <div key={m.id} className="max-w-[94%] space-y-2">
              {m.parts.map((p, i) => <PartView key={i} part={p} previous={m.parts[i - 1]} next={m.parts[i + 1]} docked={docked} />)}
              {m === last && busy && (!m.parts.length || m.status) && <p className="flex items-center gap-2 text-[13px] text-muted"><span className="flex gap-1">{[0, 1, 2].map((i) => <i key={i} className="size-1.5 animate-bounce rounded-full bg-lake" style={{ animationDelay: `${i * 0.14}s` }} />)}</span>{m.status ?? 'Un momento'}</p>}
              {m === last && !busy && m.ask.length > 0 && <div className="flex flex-wrap gap-1.5 pt-0.5">{m.ask.map((a) => <Chip key={a} onClick={() => ask(a)}>{a}</Chip>)}</div>}
            </div>
          ))}
        <div ref={end} />
      </div>

      <form className="flex items-end gap-2 border-t border-line p-2.5" onSubmit={(e) => { e.preventDefault(); ask(text) }}>
        <textarea ref={input} rows={1} value={text} maxLength={400} aria-label="Escribe a Lana" placeholder="Escribe tu pregunta" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(text) } }}
          className="field-sizing-content max-h-28 min-h-10 flex-1 resize-none rounded-lg px-3 py-2.5 ring-1 ring-line placeholder:text-muted/80 focus:outline-2 focus:outline-accent" />
        {busy ? <Button className="!size-10 px-0" aria-label="Detener la respuesta" onClick={() => { abort?.abort(); useChat.setState({ busy: false }) }}><Square size={14} /></Button>
          : <Button type="submit" tone="solid" className="!size-10 px-0" aria-label="Enviar" disabled={text.trim().length < 2}><ArrowUp size={17} /></Button>}
      </form>
    </section>
  )
}

const Chip = ({ children, onClick }: { children: string; onClick: () => void }) => (
  <button type="button" onClick={onClick} className="rounded-full bg-surface px-3 py-1.5 text-left text-[13px] font-medium text-accent ring-1 ring-accent/35 hover:bg-accent-soft">{children}</button>
)

function PartView({ part: p, previous, next, docked }: { part: Part; previous?: Part; next?: Part; docked: boolean }) {
  const set = useApp((s) => s.set)
  const load = useApp((s) => s.load)
  const [undone, setUndone] = useState(false)
  if (p.kind === 'warning') return <Note tone="warn">{p.text}</Note>
  if (p.kind === 'text') {
    const tag = next?.kind !== 'text' || next.source !== p.source
    return (
      <div>
        <p className={cx('whitespace-pre-line rounded-2xl bg-surface px-3.5 py-2.5 text-[14px] leading-relaxed ring-1 ring-line', previous?.kind !== 'text' && 'rounded-tl-sm')}>{p.text.trim()}</p>
        {tag && <p className={cx('mt-1 pl-1 text-xs', p.source === 'ia' ? 'font-medium text-[#8a5a00]' : 'text-muted')}>{ORIGIN[p.source]}</p>}
      </div>
    )
  }
  if (p.kind === 'ranking') {
    const top = Math.max(...p.rows.map((r) => r.index), 1)
    return (
      <div className="rounded-xl bg-surface p-3 ring-1 ring-line">
        <p className="mb-1.5 flex items-center gap-2 text-[13px] font-semibold"><HazardFlag hazard={p.hazard} size={15} />{p.title}</p>
        <ol>{p.rows.map((r) => (
          <li key={r.id}><button type="button" title={`Ver ${r.name}`} className="grid w-full grid-cols-[1fr_4.5rem_2.1rem] items-center gap-2 rounded px-1 py-1 text-left text-[13px] hover:bg-plane"
            onClick={() => { set({ hazard: p.hazard, zone: { type: 'place', id: r.id, name: r.name }, levers: {}, cell: null, tour: null, focus: { box: boxOf(r), at: Date.now() } }); openPanel() }}>
            <span className="truncate">{r.name.replace(/^Provincia /, '')}</span>
            <span className="h-2.5"><i className="block h-full rounded-r" style={{ width: `${(r.index / top) * 100}%`, background: LEVEL_COLORS[Math.max(1, Math.min(Math.floor(r.index / 20), 4))] }} /></span>
            <span className="nums text-right font-semibold">{num(r.index, 1)}</span></button></li>
        ))}</ol>
      </div>
    )
  }
  if (p.kind === 'report') {
    const { scenario: s } = p
    return p.full ? <ReportButton tone="solid" run={() => downloadFull(s.year, s.zone)}>Descargar informe completo</ReportButton>
      : <ReportButton run={() => download('pdf', s, p.situation)}>Descargar el PDF</ReportButton>
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
      {!docked && <Button tone="buoy" onClick={openPanel}>Ver en el mapa</Button>}
      {docked && !undone && <span>Ya está en el mapa.</span>}
      {!undone ? <Button tone="ghost" className="h-7 px-2" onClick={() => { load(p.before); setUndone(true) }}><Undo2 size={14} />Deshacer</Button> : 'Deshecho.'}
    </div>
  )
}
