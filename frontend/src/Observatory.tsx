import { Bell, BookOpen, Bookmark, Check, ChevronDown, Columns2, Compass, FileText, Link2, User } from 'lucide-react'
import { useMemo, useState } from 'react'
import { closePanel } from './lib/panel'
import { buildRaster } from './lib/projection'
import { useCurrentScenario, useMetaData, useNotifications, useReferenceScenario, useSimulation, useUser } from './lib/queries'
import { encodeScenario, relevantLevers, useApp } from './lib/store'
import type { Scenario } from './lib/types'
import { MapStage } from './map/MapStage'
import { CellPanel } from './panels/CellPanel'
import { ComparePanel, describeSide } from './panels/ComparePanel'
import { HazardPicker, LeverPanel, SituationPicker, ZonePicker } from './panels/Controls'
import { Results } from './panels/Results'
import { Timeline } from './panels/Timeline'
import { Button, Note } from './ui/controls'

/** Contenido del panel: controles, mapa, línea de tiempo y resultados. */
export default function Observatory({ linkError }: { linkError: string }) {
  const meta = useMetaData()
  const raster = useMemo(() => buildRaster(meta.region), [meta])
  const { compare, reference, cell, levers, hazard, year } = useApp()
  const scenario = useCurrentScenario()
  const refScenario = useReferenceScenario(scenario)
  const sim = useSimulation(scenario)
  const ref = useSimulation(refScenario)
  const zone = sim.data?.summary.zone
  const labels: [string, string] = [
    describeSide(reference?.year ?? year, reference ? relevantLevers(reference.levers, hazard, meta) : {}),
    describeSide(year, relevantLevers(levers, hazard, meta)),
  ]
  return (
    <div className="flex h-full flex-col">
      <TopBar scenario={scenario} />
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:grid lg:grid-cols-[19.5rem_minmax(0,1fr)_22rem] lg:overflow-hidden">
        <aside aria-label="Escenario" className="order-2 bg-surface lg:order-1 lg:flex lg:min-h-0 lg:flex-col lg:border-r lg:border-line">
          <div className="min-h-0 flex-1 lg:overflow-y-auto">
            <HazardPicker />
            <SituationPicker />
            <ZonePicker name={zone?.name} km2={scenario.zone ? zone?.km2 : undefined} />
            <LeverPanel />
          </div>
          <div className="hidden h-20 shrink-0 border-t border-line bg-sky/50 lg:block" />{/* lugar de Lana */}
        </aside>
        <main className="order-1 flex min-w-0 flex-col lg:order-2 lg:min-h-0">
          <div className="h-[56dvh] min-h-80 lg:h-auto lg:min-h-0 lg:flex-1">
            <MapStage raster={raster} current={sim.data} reference={ref.data} labels={labels} busy={sim.isFetching || ref.isFetching} />
          </div>
          <Timeline history={sim.data?.summary.history} zone={zone?.name} />
        </main>
        <aside aria-label="Resultados" className="order-3 bg-surface max-lg:pb-24 lg:overflow-y-auto lg:border-l lg:border-line">
          {linkError && <div className="p-4 pb-0"><Note tone="warn">{linkError}</Note></div>}
          {sim.error && <div className="p-4"><Note tone="error">{sim.error.message}</Note></div>}
          {cell !== null ? <CellPanel scenario={scenario} />
            : compare !== 'off' ? <ComparePanel a={ref.data} b={sim.data} />
            : sim.data && <Results sim={sim.data} scenario={scenario} stale={sim.isPlaceholderData} />}
        </aside>
      </div>
    </div>
  )
}

function TopBar({ scenario }: { scenario: Scenario }) {
  const { compare, tour, set } = useApp()
  const user = useUser()
  const news = useNotifications(!!user.data)
  const unread = news.data?.filter((n) => !n.read_at).length ?? 0
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(`${location.origin}/?e=${encodeScenario(scenario)}`)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <header className="relative flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line bg-surface px-3 pb-2 pt-3.5">
      <button type="button" onClick={closePanel} aria-label="Cerrar el observatorio" className="absolute inset-x-0 top-0 mx-auto grid h-3.5 w-24 place-items-center"><i className="h-1 w-10 rounded-full bg-line" /></button>
      <div className="flex items-center gap-1.5">
        <Button tone="ghost" className="px-2" onClick={closePanel}><ChevronDown size={17} />Cerrar</Button>
        <h2 className="display text-[18px] font-semibold" id="panel-title" tabIndex={-1}>Observatorio de riesgos</h2>
      </div>
      <nav aria-label="Acciones" className="flex items-center gap-1 max-lg:-mx-1 max-lg:w-full max-lg:overflow-x-auto max-lg:px-1 max-lg:py-0.5">
        <Button tone="solid" onClick={() => set({ dialog: 'reports' })}><FileText size={15} />Informes</Button>
        <Button tone="ghost" active={!!tour} onClick={() => set({ tour: tour ? null : { leg: 'provincias', step: 0, playing: true } })}><Compass size={15} />Recorrido</Button>
        <Button tone="ghost" active={compare !== 'off'} onClick={() => set({ compare: compare === 'off' ? 'split' : 'off', cell: null, tour: null, ...(compare === 'off' && { variable: 'index' as const }) })}><Columns2 size={15} />Comparar</Button>
        <Button tone="ghost" onClick={() => set({ dialog: 'saved' })}><Bookmark size={15} />Guardados</Button>
        <Button tone="ghost" onClick={copy}>{copied ? <Check size={15} /> : <Link2 size={15} />}{copied ? 'Enlace copiado' : 'Compartir'}</Button>
        <Button tone="ghost" onClick={() => set({ dialog: 'alerts' })}><Bell size={15} />Alertas{unread > 0 && <span className="nums grid h-4.5 min-w-4.5 place-items-center rounded-full bg-more px-1 text-[11px] font-semibold text-white">{unread}</span>}</Button>
        <Button tone="ghost" onClick={() => set({ dialog: 'method' })}><BookOpen size={15} />Método y datos</Button>
        <Button tone="ghost" onClick={() => set({ dialog: 'account' })}><User size={15} />{user.data ? user.data.name.split(' ')[0] : 'Entrar'}</Button>
      </nav>
    </header>
  )
}
