import { ArrowDown, ArrowUp, Map as MapIcon } from 'lucide-react'
import { useMemo, useState } from 'react'
import { downloadFull } from '../lib/api'
import { LEVEL_COLORS } from '../lib/colors'
import { num, people } from '../lib/format'
import { boxOf } from '../lib/geo'
import { openPanel } from '../lib/panel'
import { useMetaData, useZones } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Hazard, ZoneKind, ZoneRow } from '../lib/types'
import { Button, Note, Segmented, cx } from '../ui/controls'
import { HazardFlag } from '../ui/flags'
import { ReportButton } from './SituationBoard'

const KINDS: { value: ZoneKind; label: string }[] = [
  { value: 'provincia', label: 'Provincias' }, { value: 'municipio', label: 'Municipios' }, { value: 'macrodistrito', label: 'Macrodistritos' }, { value: 'distrito', label: 'Distritos de El Alto' }, { value: 'zona', label: 'Barrios' },
]

/** Lo que hay que saber antes de leer el orden como una clasificación. Resume la validación de «Método y datos». */
const CAUTION: Partial<Record<Hazard, string>> = {
  landslide: 'Toma este orden como una pista. Casi solo el municipio de La Paz tiene mapa geológico, y al comparar la ciudad con la cordillera el índice no acertó más que el azar.',
  heat: 'Muestra dónde hay calor, construcción y poca sombra, no la temperatura. La altitud por sí sola predice mejor el calor nocturno.',
}

/** Todas las zonas con su índice en cada riesgo, ordenables. */
export function ZoneLog({ year }: { year: number }) {
  const meta = useMetaData()
  const set = useApp((s) => s.set)
  const zones = useZones(year)
  const [kind, setKind] = useState<ZoneKind>('provincia')
  const [by, setBy] = useState<Hazard>('landslide')
  const [down, setDown] = useState(true)
  const [all, setAll] = useState(false)
  const hazards = Object.keys(meta.hazards) as Hazard[]
  const rows = useMemo(() => (zones.data ?? []).filter((z) => z.kind === kind).sort((a, b) => (b.index[by] - a.index[by]) * (down ? 1 : -1)), [zones.data, kind, by, down])
  const go = (z: ZoneRow) => {
    set({ hazard: by, year, levers: {}, zone: { type: 'place', id: z.id, name: z.name }, focus: { box: boxOf(z), at: Date.now() }, cell: null, compare: 'off', variable: 'index', tour: null })
    openPanel()
  }
  return (
    <div>
      <div className="relative max-w-full overflow-x-auto pb-1"><Segmented label="División territorial" value={kind} onChange={(k) => { setKind(k); setAll(false) }} options={KINDS} className="w-max" /></div>
      {zones.error && <Note tone="error">{zones.error.message}</Note>}
      <div className="relative mt-3 overflow-x-auto">
        <table className="w-full min-w-[40rem] border-collapse text-left">
          <thead><tr className="border-b-2 border-ink text-[13px]">
            <th scope="col" className="py-2 pr-3 font-semibold">Zona</th><th scope="col" className="px-3 text-right font-semibold">Habitantes</th>
            {hazards.map((h) => (
              <th key={h} scope="col" aria-sort={by === h ? (down ? 'descending' : 'ascending') : undefined} className="px-2">
                <button type="button" className={cx('inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded px-1.5 font-semibold hover:bg-plane', by !== h && 'text-muted')}
                  onClick={() => (by === h ? setDown(!down) : (setBy(h), setDown(true)))}>
                  <HazardFlag hazard={h} size={15} />{meta.hazards[h].label}{by === h && (down ? <ArrowDown size={13} /> : <ArrowUp size={13} />)}
                </button>
              </th>
            ))}
            <th scope="col"><span className="sr-only">Acciones</span></th>
          </tr></thead>
          <tbody>
            {(all ? rows : rows.slice(0, 9)).map((z) => (
              <tr key={z.id} className="border-b border-line hover:bg-plane/60">
                <th scope="row" className="py-2 pr-3 font-medium">{z.name.replace(/^Provincia /, '')}</th><td className="nums px-3 text-right text-muted">{people(z.population)}</td>
                {hazards.map((h) => (
                  <td key={h} className="px-3.5 align-middle"><span className={cx('nums flex items-center gap-2', by === h && 'font-semibold')}>
                    <i className="size-3.5 rounded-[3px] ring-1 ring-ink/15" style={{ background: LEVEL_COLORS[Math.min(Math.floor(z.index[h] / 20), 4)] }} />{num(z.index[h], 1)}</span></td>
                ))}
                <td className="py-1 text-right"><span className="inline-flex gap-1">
                  <Button tone="ghost" onClick={() => go(z)} aria-label={`Ver ${z.name} en el mapa`}><MapIcon size={14} />Mapa</Button>
                  <ReportButton tone="ghost" run={() => downloadFull(year, { type: 'place', id: z.id, name: z.name })} label={`Informe completo de ${z.name}`}>PDF</ReportButton></span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {CAUTION[by] && (by === 'heat' || kind !== 'zona' && kind !== 'distrito') && <p className="mt-3 max-w-3xl text-[13px] text-muted">{CAUTION[by]}</p>}
      {rows.length > 9 && <Button className="mt-3" onClick={() => setAll(!all)}>{all ? 'Ver menos' : `Ver las ${rows.length} zonas`}</Button>}
    </div>
  )
}
