import { ArrowLeft } from 'lucide-react'
import { num, people, signed } from '../lib/format'
import { useCell } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Scenario } from '../lib/types'
import { Bars, YearChart } from '../ui/charts'
import { Button, Note, Section } from '../ui/controls'

const LEVELS = ['Muy bajo', 'Bajo', 'Medio', 'Alto', 'Muy alto']

export function CellPanel({ scenario }: { scenario: Scenario }) {
  const { cell, set, hazard } = useApp()
  const q = useCell(cell, scenario)
  const d = q.data
  const back = <Button tone="ghost" className="-ml-2" onClick={() => set({ cell: null })}><ArrowLeft size={15} />Volver a la zona</Button>
  if (q.error) return <div className="space-y-3 p-4">{back}<Note tone="error">{q.error.message}</Note></div>
  if (!d) return <div className="p-4">{back}</div>
  const c = d.conditions
  const facts: [string, string][] = [
    ['Altitud', `${num(c.elevation)} m`], ['Pendiente media', `${num(c.slope, 1)}°`], ['Cobertura', c.landcover],
    ...(hazard === 'landslide' ? [['Geología', c.geology ?? 'Sin mapa geológico'], ['Lluvia del evento', `${num(c.rain_event_mm)} mm`]] as [string, string][]
      : hazard === 'drought' ? [['Lluvia anual', `${num(c.ppt_year)} mm`]] as [string, string][] : [['Temperatura máxima', `${num(c.tmax, 1)} °C`]] as [string, string][]),
    ['Vegetación', `${num(c.veg_pct)} %`], ['Superficie construida', `${num(c.built_pct)} %`],
    ['Personas', people(d.population)], ['Hospital más cercano', `${num(d.hospital_min)} min`],
  ]
  return (
    <div>
      <div className="px-4 pb-4 pt-3">
        {back}
        <h2 className="mt-1 text-lg font-semibold leading-tight">{d.place}</h2>
        <p className="text-[13px] text-muted">{d.municipality}. Celda de 500 × 500 m</p>
        <div className="mt-2 flex items-end gap-3">
          <span className="display text-[3.4rem] font-semibold leading-[0.95]">{num(d.index, 1)}</span>
          <span className="pb-1 leading-tight"><span className="block font-semibold">Nivel {LEVELS[d.level].toLowerCase()}</span>
            <span className="text-[13px] text-muted">±{num(d.sd, 1)} puntos{Math.abs(d.delta) >= 0.05 && `; ${signed(d.delta)} frente a la base`}</span></span>
        </div>
        {!d.in_zone && <div className="mt-3"><Note>Esta celda está fuera de la zona elegida, así que los cambios no la afectan.</Note></div>}
      </div>
      <Section title="Por qué tiene este índice"><Bars items={d.factors} /></Section>
      {d.effects.some((e) => Math.abs(e.points) >= 0.05) && <Section title="Qué causó el cambio"><Bars items={d.effects} diverging /></Section>}
      <Section title="Condiciones">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[13px]">
          {facts.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-right">{v}</dd></div>)}
        </dl>
      </Section>
      <Section title="Evolución sin cambios simulados">
        <div className="pt-5"><YearChart history={d.history} year={scenario.year} label={`Índice de ${d.place} por año`} /></div>
        <div className="nums mt-1 flex justify-between text-xs text-muted"><span>{d.history.years[0]}</span><span>{d.history.years.at(-1)}</span></div>
        <p className="mt-1 text-[13px] text-muted">{d.history.trend.significant ? `Tendencia de ${signed(d.history.trend.per_decade)} puntos por década.` : 'Sin tendencia estadísticamente clara.'}</p>
      </Section>
    </div>
  )
}
