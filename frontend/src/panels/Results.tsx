import { Download, Loader2, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { type ExplainEvent, download, explainStream } from '../lib/api'
import { km2, num, people, signed } from '../lib/format'
import { ReportButton } from '../home/SituationBoard'
import { useMetaData } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Scenario, Simulation } from '../lib/types'
import { Bars, LevelBars } from '../ui/charts'
import { Button, Note, Section, cx } from '../ui/controls'

const LEVELS = ['Muy bajo', 'Bajo', 'Medio', 'Alto', 'Muy alto']

export function Results({ sim, scenario, stale }: { sim: Simulation; scenario: Scenario; stale: boolean }) {
  const { summary: s, narrative, provenance } = sim
  const set = useApp((x) => x.set)
  const changed = s.effects.length > 0
  const delta = s.index.scenario - s.index.base
  return (
    <div className={cx('transition-opacity', stale && 'opacity-60')}>
      <div className="px-4 pb-4 pt-4">
        <p className="truncate text-[13px] text-muted">{s.zone.name}, {km2(s.zone.km2)} km²</p>
        <div className="mt-0.5 flex items-end gap-3">
          <span className="display text-[3.4rem] font-semibold leading-[0.95]">{num(s.index.scenario, 1)}</span>
          <span className="pb-1 leading-tight">
            <span className="block font-semibold">Nivel {LEVELS[Math.min(Math.floor(s.index.scenario / 20), 4)].toLowerCase()}</span>
            <span className="text-[13px] text-muted">{changed ? <>{signed(delta)} frente a la base ({num(s.index.base, 1)})</> : 'índice medio, de 0 a 100'}</span>
          </span>
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-[13px]">
          <dt className="text-muted">Rango probable</dt><dd className="nums text-right">{num(s.index.range[0], 1)} a {num(s.index.range[1], 1)}</dd>
          <dt className="text-muted">Área en nivel alto o más</dt><dd className="nums text-right">{km2(s.high_km2.scenario)} km²</dd>
          <dt className="text-muted">Personas en esa área</dt>
          <dd className="nums text-right">{people(s.population.high)}{changed && Math.abs(s.population.high - s.population.high_base) >= 100 && ` (${s.population.high > s.population.high_base ? '+' : '−'}${people(Math.abs(s.population.high - s.population.high_base))})`}</dd>
          <dt className="text-muted">Confianza</dt><dd className="text-right font-semibold">{s.confidence.level}</dd>
        </dl>
      </div>

      <ReportBar scenario={scenario} />

      <Section title="Hallazgos">
        <div className="space-y-1.5 text-[13.5px] leading-relaxed">{narrative.map((p) => <p key={p}>{p}</p>)}</div>
        <LocalAi key={provenance.run_id} scenario={scenario} />
      </Section>

      {changed && (
        <Section title="Qué causó el cambio">
          <Bars items={s.effects} diverging />
          <p className="mt-2 text-xs text-muted">Puntos del índice que aporta cada variable. Suman el cambio total de {signed(delta)}, salvo redondeo.</p>
        </Section>
      )}
      <Section title="De qué se compone el índice">
        <Bars items={s.factors} />
        <p className="mt-2 text-xs text-muted">Puntos promedio. Suman {num(s.index.scenario, 1)}.</p>
      </Section>
      <Section title="Territorio por nivel"><LevelBars rows={s.levels.scenario} base={changed ? s.levels.base : undefined} labels={s.levels.labels} /></Section>

      <Section title="Puntos críticos">
        {s.top.length ? (
          <ol>
            {s.top.map((t, i) => (
              <li key={t.cell}>
                <button type="button" className="grid w-full grid-cols-[1.5rem_1fr_auto] items-baseline gap-x-1.5 rounded-md px-1 py-1.5 text-left hover:bg-plane"
                  onClick={() => set({ cell: t.cell, focus: { center: t.center, at: Date.now() } })}>
                  <span className="nums font-semibold">{i + 1}</span>
                  <span className="truncate font-medium">{t.place}</span>
                  <span className="nums font-semibold">{num(t.index)}</span>
                  <span className="col-start-2 truncate text-xs text-muted">{t.municipality}, {people(t.population)} personas. {t.factors[0].label}</span>
                  <span className="nums text-right text-xs text-muted">prioridad {num(t.priority)}</span>
                </button>
              </li>
            ))}
          </ol>
        ) : <p className="text-[13px] text-muted">No hay celdas habitadas en riesgo en esta zona.</p>}
      </Section>

      <Section title={`Confianza ${s.confidence.level.toLowerCase()}`}>
        <ul className="list-disc space-y-1 pl-4 text-[13px] text-muted">{s.confidence.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        <p className="mt-2 text-[13px] text-muted">El índice ordena zonas por condiciones favorables al riesgo. No es una probabilidad ni reemplaza un estudio de campo.</p>
      </Section>
      <ExportBar scenario={scenario} sim={sim} />
    </div>
  )
}

/** El informe es el resultado que se lleva la persona: va arriba, no al final. */
function ReportBar({ scenario }: { scenario: Scenario }) {
  const meta = useMetaData()
  const set = useApp((s) => s.set)
  const same = (x: object) => JSON.stringify(Object.entries(x).sort())
  const key = Object.keys(meta.situations).find((k) => meta.situations[k].hazard === scenario.hazard && same(meta.situations[k].levers) === same(scenario.levers))
  return (
    <div className="mx-4 mb-4 rounded-lg bg-plane px-3.5 py-3">
      <p className="text-[13.5px] font-semibold">{key ? `Informe: ${meta.situations[key].title.toLowerCase()}` : 'Informe de esta situación'}</p>
      <p className="mb-2.5 text-xs text-muted">Mapas, causas, puntos críticos y qué revisar en terreno.</p>
      <div className="flex flex-wrap gap-2">
        <ReportButton tone="solid" run={() => download('pdf', scenario, key)}>Descargar PDF</ReportButton>
        <Button onClick={() => set({ dialog: 'reports' })}>Ver las seis situaciones</Button>
      </div>
    </div>
  )
}

function ExportBar({ scenario, sim }: { scenario: Scenario; sim: Simulation }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')
  const run = async (f: 'csv' | 'geojson') => {
    setBusy(f)
    setError('')
    try { await download(f, scenario) } catch (e) { setError((e as Error).message) } finally { setBusy(null) }
  }
  return (
    <Section title="Datos de este resultado">
      <div className="flex gap-2">
        {(['csv', 'geojson'] as const).map((f) => (
          <Button key={f} className="flex-auto whitespace-nowrap" disabled={!!busy} onClick={() => run(f)}>
            {busy === f ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}{f === 'csv' ? 'CSV' : 'GeoJSON'}
          </Button>
        ))}
      </div>
      {error && <div className="mt-2"><Note tone="error">{error}</Note></div>}
      <p className="mt-2.5 text-xs text-muted">Ejecución <code>{sim.provenance.run_id}</code>, datos <code>{sim.provenance.dataset_version}</code>, modelo {sim.provenance.model_version}</p>
    </Section>
  )
}

/** Redacción opcional de la IA local. El texto calculado siempre está visible arriba. */
function LocalAi({ scenario }: { scenario: Scenario }) {
  const [text, setText] = useState('')
  const [end, setEnd] = useState<Exclude<ExplainEvent, { type: 'text' }> | null>(null)
  const [running, setRunning] = useState(false)
  const abort = useRef<AbortController | null>(null)
  useEffect(() => () => abort.current?.abort(), [])

  const start = () => {
    abort.current?.abort()
    const ctl = (abort.current = new AbortController())
    setText('')
    setEnd(null)
    setRunning(true)
    explainStream(scenario, (e) => (e.type === 'text' ? setText((t) => t + e.text) : setEnd(e)), ctl.signal)
      .catch((e: Error) => { if (!ctl.signal.aborted) setEnd({ type: 'error', message: e.message }) })
      .finally(() => { if (!ctl.signal.aborted) setRunning(false) })
  }
  return (
    <div className="mt-3">
      {!running && !text && <Button onClick={start}><Sparkles size={14} />Resumir con la IA local</Button>}
      {(running || text) && (
        <div className="border-l-2 border-accent pl-3" aria-live="polite">
          <p className="mb-1 flex items-center gap-1.5 text-xs text-muted">
            {running && <Loader2 size={12} className="animate-spin" />}
            {running ? (text ? 'Redactando' : 'Leyendo los hallazgos; en este equipo tarda cerca de un minuto') : 'Resumen de la IA local'}
          </p>
          <p className="whitespace-pre-line text-[13.5px] leading-relaxed">{text}</p>
        </div>
      )}
      {end?.type === 'error' && <div className="mt-2"><Note tone="error">{end.message}</Note></div>}
      {end?.type === 'done' && (end.unsupported.length
        ? <div className="mt-2"><Note tone="warn">Estas cifras no están en el cálculo, no las uses: {end.unsupported.join('; ')}.</Note></div>
        : <p className="mt-1.5 text-xs text-muted">Las cifras salen del cálculo, pero la redacción puede tener errores: vale el texto de arriba. Modelo {end.model}.</p>)}
    </div>
  )
}
