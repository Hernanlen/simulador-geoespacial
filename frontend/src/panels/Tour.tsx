import { Pause, Play, SkipBack, SkipForward, X } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { LEVEL_COLORS } from '../lib/colors'
import { num, people } from '../lib/format'
import { boxOf, route } from '../lib/geo'
import { useMetaData, useZones } from '../lib/queries'
import { type Leg, useApp } from '../lib/store'
import type { Hazard, ZoneKind } from '../lib/types'
import { Lana } from '../ui/Lana'
import { Button, Segmented } from '../ui/controls'
import { HazardFlag } from '../ui/flags'

const LEG: Record<Leg, { label: string; kind: ZoneKind }> = {
  provincias: { label: 'Provincias', kind: 'provincia' }, ciudad: { label: 'Ciudad de La Paz', kind: 'macrodistrito' }, alto: { label: 'El Alto', kind: 'distrito' }, municipios: { label: 'Municipios', kind: 'municipio' },
}
const STAY = 6500

/** Recorrido: visita las zonas una por una, siempre a la más cercana. */
export function Tour() {
  const meta = useMetaData()
  const { tour, year, set } = useApp()
  const zones = useZones(year)
  const leg = tour!.leg
  const stops = useMemo(() => route((zones.data ?? []).filter((z) => z.kind === LEG[leg].kind)), [zones.data, leg])
  const step = Math.min(tour!.step, Math.max(stops.length - 1, 0)), stop = stops[step], playing = tour!.playing
  const go = (p: Partial<NonNullable<typeof tour>>) => set({ tour: { ...tour!, ...p } })

  useEffect(() => {
    if (stop) set({ zone: { type: 'place', id: stop.id, name: stop.name }, levers: {}, cell: null, compare: 'off', focus: { box: boxOf(stop), at: Date.now() } })
  }, [stop?.id, set]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing || !stops.length) return
    const t = setTimeout(() => {
      const now = useApp.getState().tour
      if (now) set({ tour: step + 1 < stops.length ? { ...now, step: step + 1 } : { ...now, playing: false } })
    }, STAY)
    return () => clearTimeout(t)
  }, [playing, step, stops.length, set])

  if (!stop) return null
  return (
    <section aria-label="Recorrido por las zonas" className="absolute inset-x-3 bottom-3 z-20 mx-auto max-w-2xl overflow-hidden rounded-xl bg-surface shadow-[0_10px_34px_rgb(11_28_48/.3)] ring-1 ring-line">
      <div className="h-1 bg-plane"><div key={`${stop.id}-${playing}`} className="h-full bg-buoy" style={playing ? { animation: `tour ${STAY}ms linear both` } : { width: '100%' }} /></div>
      <div className="flex items-center gap-3 py-2 pl-2 pr-3">
        <Lana width={58} height={69} className="hidden shrink-0 sm:block" mood={playing ? 'talking' : 'idle'} />
        <div className="min-w-0 flex-1" aria-live="polite">
          <p className="truncate text-[15px] font-semibold">{stop.name} <span className="nums text-[13px] font-normal text-muted">{step + 1} de {stops.length}, {people(stop.population)} habitantes</span></p>
          <p className="nums mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
            {(Object.keys(meta.hazards) as Hazard[]).map((h) => <span key={h} className="flex items-center gap-1.5"><HazardFlag hazard={h} size={14} />{meta.hazards[h].label}<i className="size-3 rounded-[3px] ring-1 ring-ink/15" style={{ background: LEVEL_COLORS[Math.min(Math.floor(stop.index[h] / 20), 4)] }} /><b className="font-semibold">{num(stop.index[h])}</b></span>)}
          </p>
        </div>
        <div className="flex shrink-0">
          <Button tone="ghost" className="w-8 px-0" aria-label="Zona anterior" disabled={!step} onClick={() => go({ step: step - 1 })}><SkipBack size={15} /></Button>
          <Button tone="ghost" className="w-8 px-0" aria-label={playing ? 'Pausar el recorrido' : 'Seguir el recorrido'} onClick={() => go({ playing: !playing, ...(!playing && step === stops.length - 1 && { step: 0 }) })}>{playing ? <Pause size={16} /> : <Play size={16} />}</Button>
          <Button tone="ghost" className="w-8 px-0" aria-label="Zona siguiente" disabled={step >= stops.length - 1} onClick={() => go({ step: step + 1 })}><SkipForward size={15} /></Button>
          <Button tone="ghost" className="w-8 px-0" aria-label="Terminar el recorrido" onClick={() => set({ tour: null })}><X size={16} /></Button>
        </div>
      </div>
      <Segmented label="Tramo" value={leg} onChange={(l) => set({ tour: { leg: l, step: 0, playing: true } })} className="rounded-none" options={(Object.keys(LEG) as Leg[]).map((l) => ({ value: l, label: LEG[l].label }))} />
    </section>
  )
}
