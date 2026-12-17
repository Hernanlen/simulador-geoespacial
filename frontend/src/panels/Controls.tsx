import { useQuery } from '@tanstack/react-query'
import { Circle, MapPin, Pentagon, RotateCcw, X } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { api } from '../lib/api'
import { UNIT, leverText, num } from '../lib/format'
import { boxOf } from '../lib/geo'
import { useMetaData } from '../lib/queries'
import { relevantLevers, useApp } from '../lib/store'
import type { Envelope, Hazard, LeverKey } from '../lib/types'
import { Button, Section, Slider, cx, inputClass } from '../ui/controls'
import { HazardFlag } from '../ui/flags'

const STEP: Partial<Record<LeverKey, number>> = { temp_delta: 0.5, precip_pct: 5, veg_pct: 5, urban_pct: 5, road_speed_pct: 5 }
const HINT: Partial<Record<LeverKey, string>> = {
  duration_days: 'Días seguidos de lluvia del evento',
  urban_pct: 'Crece junto a la ciudad existente',
  road_speed_pct: 'No cambia la amenaza, cambia la prioridad',
}

export function HazardPicker() {
  const meta = useMetaData()
  const { hazard, set } = useApp()
  return (
    <div role="radiogroup" aria-label="Riesgo" className="grid grid-cols-3 gap-1.5 px-4 pt-4">
      {(Object.keys(meta.hazards) as Hazard[]).map((h) => (
        <button key={h} type="button" role="radio" aria-checked={h === hazard} onClick={() => set({ hazard: h })}
          className={cx('flex flex-col items-center gap-1.5 rounded-lg px-0.5 py-2.5 text-[12.5px] leading-tight transition-colors', h === hazard ? 'bg-ink font-semibold text-white' : 'bg-plane text-muted hover:text-ink')}>
          <HazardFlag hazard={h} size={22} />{meta.hazards[h].label}
        </button>
      ))}
    </div>
  )
}

export function LeverPanel() {
  const meta = useMetaData()
  const { hazard, levers, setLever, set } = useApp()
  const keys = meta.relevant[hazard]
  const changed = keys.some((k) => levers[k] !== undefined)
  return (
    <Section title="¿Qué pasa si…?" aside={changed && <Button tone="ghost" onClick={() => set({ levers: {} })}><RotateCcw size={14} />Quitar cambios</Button>}>
      <div className="space-y-2.5">
        {keys.map((k) => {
          const m = meta.levers[k]
          const v = levers[k] ?? m.default
          return (
            <Slider key={k} label={m.label} value={v} min={m.min} max={m.max} step={STEP[k]} neutral={m.default} hint={HINT[k]}
              text={v === 0 ? `0 ${UNIT[k]}` : leverText(k, v)} onChange={(n) => setLever(k, n, m.default)} />
          )
        })}
      </div>
    </Section>
  )
}

interface PlaceHit { id: number; name: string; kind: string; box: Envelope }
/** Situaciones preparadas del riesgo elegido, a un clic. */
export function SituationPicker() {
  const meta = useMetaData()
  const { hazard, levers, set } = useApp()
  const now = JSON.stringify(Object.entries(relevantLevers(levers, hazard, meta)).sort())
  return (
    <div className="space-y-1.5 px-4 pb-4 pt-3">
      {Object.entries(meta.situations).filter(([, s]) => s.hazard === hazard).map(([key, s]) => {
        const on = now === JSON.stringify(Object.entries(s.levers).sort())
        return (
          <button key={key} type="button" aria-pressed={on} onClick={() => set({ levers: on ? {} : s.levers, tour: null })}
            className={cx('block w-full rounded-md px-3 py-2 text-left ring-1 transition-colors', on ? 'bg-accent-soft ring-accent/60' : 'ring-line hover:bg-plane')}>
            <span className={cx('block text-[13.5px] font-semibold', on && 'text-accent')}>{s.title}</span><span className="block text-xs text-muted">{s.text}</span>
          </button>
        )
      })}
    </div>
  )
}

export function ZonePicker({ name, km2 }: { name?: string; km2?: number }) {
  const meta = useMetaData()
  const { zone, draw, set } = useApp()
  const [text, setText] = useState('')
  const q = useDeferredValue(text.trim())
  const hits = useQuery({
    queryKey: ['places', q], queryFn: () => api<PlaceHit[]>(`/places?q=${encodeURIComponent(q)}`), enabled: q.length > 1, staleTime: Infinity,
  })
  const pick = (h: PlaceHit) => {
    set({ zone: { type: 'place', id: h.id, name: h.name }, cell: null, focus: { box: boxOf(h), at: Date.now() } })
    setText('')
  }
  return (
    <Section title="Zona">
      {zone ? (
        <div className="flex items-center justify-between gap-2 rounded-md bg-accent-soft py-1 pl-3 pr-1">
          <span className="min-w-0"><b className="block truncate font-semibold">{zone.type === 'place' ? zone.name : name ?? 'Zona dibujada'}</b>
            {km2 !== undefined && <span className="text-xs text-muted">{num(km2, km2 < 10 ? 1 : 0)} km². Los cambios se aplican solo aquí.</span>}</span>
          <Button tone="ghost" className="w-8 px-0" aria-label="Volver a toda la región" title="Volver a toda la región" onClick={() => set({ zone: null, focus: { box: meta.region.bbox, at: Date.now() } })}><X size={16} /></Button>
        </div>
      ) : (
        <p className="mb-2 text-[13px] text-muted">Toda la región. Busca un lugar o dibuja un área para acotar los cambios y las cifras.</p>
      )}
      <div className="relative mt-2">
        <MapPin size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-muted" />
        <input className={`${inputClass} pl-8`} placeholder="Barrio, municipio o provincia" aria-label="Buscar un lugar" value={text}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && hits.data?.[0]) pick(hits.data[0]); if (e.key === 'Escape') setText('') }} />
        {q.length > 1 && hits.data && (
          <ul className="absolute inset-x-0 top-10 z-20 max-h-64 overflow-y-auto rounded-md bg-surface py-1 shadow-[0_8px_28px_rgb(16_38_63/.18)] ring-1 ring-line">
            {hits.data.map((h) => (
              <li key={h.id}><button type="button" className="flex w-full justify-between gap-2 px-3 py-1.5 text-left hover:bg-plane" onClick={() => pick(h)}>
                <span className="truncate">{h.name}</span><span className="text-xs text-muted">{h.kind}</span></button></li>
            ))}
            {!hits.data.length && <li className="px-3 py-1.5 text-muted">No hay lugares con ese nombre</li>}
          </ul>
        )}
      </div>
      <div className="mt-2 grid grid-cols-2 gap-2">
        <Button active={draw === 'polygon'} onClick={() => set({ draw: draw === 'polygon' ? null : 'polygon' })}><Pentagon size={15} />Dibujar área</Button>
        <Button active={draw === 'circle'} onClick={() => set({ draw: draw === 'circle' ? null : 'circle' })}><Circle size={15} />Radio</Button>
      </div>
    </Section>
  )
}
