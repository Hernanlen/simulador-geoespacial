import { Pin } from 'lucide-react'
import { km2, leverText, num, people, signed } from '../lib/format'
import { useMetaData } from '../lib/queries'
import { relevantLevers, useApp } from '../lib/store'
import type { LeverKey, Levers, Simulation } from '../lib/types'
import { LevelBars } from '../ui/charts'
import { Button, Note, Section, Segmented, inputClass } from '../ui/controls'

export function describeSide(year: number, levers: Partial<Levers>): string {
  const parts = Object.entries(levers).map(([k, v]) => `${({ precip_pct: 'lluvia', duration_days: 'evento de', temp_delta: 'temperatura', veg_pct: 'vegetación', urban_pct: 'ciudad', road_speed_pct: 'velocidad vial' } as const)[k as LeverKey]} ${leverText(k as LeverKey, v)}`)
  return `${year}, ${parts.length ? parts.join(', ') : 'sin cambios'}`
}

const peopleDiff = (d: number) => (Math.abs(d) < 50 ? '0' : `${d > 0 ? '+' : '−'}${people(Math.abs(d))}`)

export function ComparePanel({ a, b }: { a?: Simulation; b?: Simulation }) {
  const meta = useMetaData()
  const { compare, reference, year, levers, hazard, set } = useApp()
  const ref = reference ?? { label: 'Situación base', year, levers: {} }
  const refLevers = relevantLevers(ref.levers, hazard, meta)
  const same = ref.year === year && JSON.stringify(refLevers) === JSON.stringify(relevantLevers(levers, hazard, meta))
  const rows: [string, string, string, string][] = a && b ? [
    ['Índice medio', num(a.summary.index.scenario, 1), num(b.summary.index.scenario, 1), signed(b.summary.index.scenario - a.summary.index.scenario)],
    ['Área alta o más, km²', km2(a.summary.high_km2.scenario), km2(b.summary.high_km2.scenario), signed(b.summary.high_km2.scenario - a.summary.high_km2.scenario, Math.abs(b.summary.high_km2.scenario - a.summary.high_km2.scenario) < 10 ? 1 : 0)],
    ['Personas en esa área', people(a.summary.population.high), people(b.summary.population.high), peopleDiff(b.summary.population.high - a.summary.population.high)],
    ...b.summary.factors.map((f) => {
      const prev = a.summary.factors.find((x) => x.key === f.key)!.points
      return [f.label, num(prev, 1), num(f.points, 1), signed(f.points - prev)] as [string, string, string, string]
    }),
  ] : []
  return (
    <div>
      <div className="px-4 pb-4 pt-4">
        <Segmented label="Forma de comparar" value={compare === 'diff' ? 'diff' : 'split'} onChange={(v) => set({ compare: v })}
          options={[{ value: 'split', label: 'Lado a lado' }, { value: 'diff', label: 'Mapa de diferencia' }]} />
      </div>
      <Section title="Escenarios">
        <div className="grid grid-cols-[1.5rem_1fr] items-center gap-x-2 gap-y-3 text-[13px]">
          <b className="grid size-5 place-items-center rounded bg-ink text-xs text-white">A</b>
          <div>
            <div className="flex items-center gap-2">
              <select aria-label="Año del escenario A" className={`${inputClass} !w-24`} value={ref.year} onChange={(e) => set({ reference: { ...ref, year: Number(e.target.value) } })}>
                {meta.region.years.map((y) => <option key={y}>{y}</option>)}
              </select>
              <span className="min-w-0 flex-1 text-muted">{describeSide(ref.year, refLevers).replace(/^\d+, /, '')}</span>
            </div>
          </div>
          <b className="grid size-5 place-items-center rounded bg-ink text-xs text-white">B</b>
          <span>{describeSide(year, relevantLevers(levers, hazard, meta))}</span>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => set({ reference: { label: 'Escenario fijado', year, levers } })}><Pin size={14} />Fijar B como A</Button>
          {reference && Object.keys(refLevers).length > 0 && <Button tone="ghost" onClick={() => set({ reference: { label: 'Situación base', year: ref.year, levers: {} } })}>A sin cambios</Button>}
        </div>
        {same && <div className="mt-3"><Note>A y B son iguales. Mueve un control, cambia el año base o elige otro año en A.</Note></div>}
      </Section>
      {a && b && (
        <>
          <Section title={b.summary.zone.name}>
            <table className="w-full text-[13px]">
              <thead className="text-xs text-muted"><tr><th /><th className="text-right font-normal">A</th><th className="text-right font-normal">B</th><th className="text-right font-normal">B − A</th></tr></thead>
              <tbody>
                {rows.map(([label, x, y, d], i) => (
                  <tr key={label} className={i === 3 ? 'border-t border-line' : ''}>
                    <td className="py-1 pr-2">{label}</td><td className="nums pl-2 text-right">{x}</td><td className="nums pl-2 text-right">{y}</td><td className="nums pl-2 text-right font-semibold">{d}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>
          <Section title="Territorio por nivel, A"><LevelBars rows={a.summary.levels.scenario} labels={a.summary.levels.labels} /></Section>
          <Section title="Territorio por nivel, B"><LevelBars rows={b.summary.levels.scenario} labels={b.summary.levels.labels} /></Section>
        </>
      )}
    </div>
  )
}
