import { Download, Loader2, Map as MapIcon } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { download, downloadFull } from '../lib/api'
import { LEVEL_COLORS } from '../lib/colors'
import { km2, num, people, signed } from '../lib/format'
import { openPanel } from '../lib/panel'
import { useMetaData, useSituations } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Hazard, SituationRow, Zone } from '../lib/types'
import { Button, Note, cx } from '../ui/controls'
import { HazardFlag } from '../ui/flags'

/** Descarga con estado propio: un informe tarda unos segundos en dibujarse. */
export function ReportButton({ run, children, tone, className, label }: {
  run: () => Promise<void>; children: ReactNode; tone?: 'solid' | 'line' | 'ghost' | 'buoy'; className?: string; label?: string
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const go = async () => {
    setBusy(true)
    setError('')
    try { await run() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <span className="inline-flex flex-col gap-1">
      <Button tone={tone} className={className} disabled={busy} onClick={go} aria-label={label}>{busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}{busy ? 'Preparando' : children}</Button>
      {error && <Note tone="error">{error}</Note>}
    </span>
  )
}

/** Antes y después sobre la escala 0-100, con el rango probable del resultado. */
function Shift({ row }: { row: SituationRow }) {
  const level = Math.min(Math.floor(row.scenario / 20), 4)
  return (
    <div className="relative h-7" role="img" aria-label={`El índice pasa de ${num(row.base, 1)} a ${num(row.scenario, 1)}; rango probable de ${num(row.range[0], 1)} a ${num(row.range[1], 1)}`}>
      <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
      {[0, 20, 40, 60, 80, 100].map((t) => <i key={t} className="absolute top-1/2 h-2 w-px -translate-y-1/2 bg-line" style={{ left: `${t}%` }} />)}
      <i className="absolute top-1/2 h-3.5 -translate-y-1/2 rounded-sm bg-accent/15" style={{ left: `${row.range[0]}%`, width: `${row.range[1] - row.range[0]}%` }} />
      <i className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-ink" style={{ left: `${Math.min(row.base, row.scenario)}%`, width: `${Math.abs(row.scenario - row.base)}%` }} />
      <i className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-ink bg-surface" style={{ left: `${row.base}%` }} />
      <i className="absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-ink" style={{ left: `${row.scenario}%`, background: LEVEL_COLORS[level] }} />
    </div>
  )
}

/** Las seis situaciones calculadas para una zona, cada una con su informe. */
export function SituationBoard({ year, zone, onOpen }: { year: number; zone: Zone | null; onOpen?: () => void }) {
  const meta = useMetaData()
  const set = useApp((s) => s.set)
  const board = useSituations(year, zone)
  const rows = board.data?.rows ?? []
  const show = (key: string) => {
    const s = meta.situations[key]
    set({ hazard: s.hazard, year, levers: s.levers, zone, cell: null, compare: 'off', variable: 'index', tour: null })
    openPanel()
    onOpen?.()
  }
  return (
    <div className={cx('transition-opacity', board.isPlaceholderData && 'opacity-55')} aria-busy={board.isFetching}>
      <p className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px] text-muted">
        <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-full border-2 border-ink bg-surface" />condiciones de {year}</span>
        <span className="flex items-center gap-1.5"><i className="size-3.5 rounded-full bg-lv2 ring-2 ring-ink" />con la situación</span>
        <span className="flex items-center gap-1.5"><i className="h-3 w-6 rounded-sm bg-accent/15" />rango probable</span>
        {board.isFetching && <span className="flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" />Calculando</span>}
      </p>
      {board.error && <Note tone="error">{board.error.message}</Note>}
      {(Object.keys(meta.hazards) as Hazard[]).map((h) => (
        <section key={h} className="border-t border-line py-4">
          <h3 className="mb-1 flex items-center gap-2.5 text-base font-semibold"><HazardFlag hazard={h} size={22} />{meta.hazards[h].label}</h3>
          {Object.entries(meta.situations).filter(([, s]) => s.hazard === h).map(([key, s]) => {
            const row = rows.find((r) => r.key === key)
            return (
              <article key={key} className="grid items-center gap-x-6 gap-y-2 py-3 md:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)_auto]">
                <div><h4 className="text-[15px] font-semibold">{s.title}</h4><p className="text-[13.5px] text-muted">{s.text}</p></div>
                {row ? (
                  <div>
                    <p className="nums flex items-baseline justify-between text-[13px]">
                      <span className="text-muted">{num(row.base, 1)} <span aria-hidden>→</span> <b className="text-lg font-semibold text-ink">{num(row.scenario, 1)}</b></span>
                      <span className="text-muted">{signed(row.scenario - row.base)} puntos</span>
                    </p>
                    <Shift row={row} />
                    <p className="text-[13px] text-muted">{row.high_km2 > 0 ? <>{km2(row.high_km2)} km² en nivel alto, con {people(row.people)} personas</> : 'Ninguna celda llega al nivel alto'}</p>
                  </div>
                ) : <div className="h-20 animate-pulse rounded-md bg-plane" />}
                <div className="flex gap-2 md:flex-col">
                  <ReportButton tone="solid" run={() => download('pdf', { hazard: h, year, levers: s.levers, zone }, key)} label={`Informe PDF de ${s.title}`}>Informe PDF</ReportButton>
                  <Button onClick={() => show(key)} aria-label={`Ver ${s.title} en el mapa`}><MapIcon size={14} />Ver en el mapa</Button>
                </div>
              </article>
            )
          })}
        </section>
      ))}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-deep px-5 py-4 text-white">
        <p className="max-w-xl text-[13.5px] text-white/80"><b className="block text-[15px] font-semibold text-white">Informe completo{board.data ? ` de ${board.data.zone.name}` : ''}</b>
          Los tres riesgos, las seis situaciones, los puntos críticos y qué revisar en terreno, en un solo PDF.</p>
        <ReportButton tone="buoy" run={() => downloadFull(year, zone)}>Descargar todo</ReportButton>
      </div>
      <p className="mt-3 text-xs text-muted">Son supuestos para explorar, no pronósticos. Los índices de riesgos distintos no se comparan entre sí.</p>
    </div>
  )
}
