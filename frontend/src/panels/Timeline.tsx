import { Pause, Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import { signed } from '../lib/format'
import { useMetaData } from '../lib/queries'
import { useApp } from '../lib/store'
import type { History } from '../lib/types'
import { YearChart } from '../ui/charts'
import { Button } from '../ui/controls'

export function Timeline({ history, zone }: { history?: History; zone?: string }) {
  const meta = useMetaData()
  const { year, set, hazard } = useApp()
  const [playing, setPlaying] = useState(false)
  const years = meta.region.years
  useEffect(() => {
    if (!playing) return
    const t = setInterval(() => {
      const y = useApp.getState().year
      set({ year: y >= years.at(-1)! ? years[0] : y + 1 })
    }, 1100)
    return () => clearInterval(t)
  }, [playing, set, years])
  const t = history?.trend
  return (
    <div className="grid grid-cols-[auto_1fr] items-center gap-x-4 border-t border-line bg-surface px-4 pb-2 pt-3 md:grid-cols-[12.5rem_1fr]">
      <div className="flex items-center gap-3">
        <Button tone="solid" className="!size-9 !rounded-full px-0" aria-label={playing ? 'Pausar' : 'Reproducir los años'} onClick={() => setPlaying(!playing)}>
          {playing ? <Pause size={16} /> : <Play size={16} className="translate-x-px" />}
        </Button>
        <div>
          <p className="text-xs text-muted">Año base</p>
          <p className="display text-2xl font-semibold leading-7">{year}</p>
        </div>
      </div>
      <div className="min-w-0">
        <p className="hidden text-xs text-muted sm:block">
          {meta.hazards[hazard].label}, {zone ?? meta.region.name}, sin cambios simulados.{' '}
          {t && (t.significant ? `Tendencia: ${signed(t.per_decade)} puntos por década.` : 'Sin tendencia clara.')}
        </p>
        {history && <div className="pt-7"><YearChart history={history} year={year} onPick={(y) => { setPlaying(false); set({ year: y }) }} height={42} label="Índice medio por año" /></div>}
        <input type="range" className="slider !h-4" min={years[0]} max={years.at(-1)} value={year} aria-label="Año base"
          style={{ '--a': '0%', '--b': '0%', paddingInline: `calc(${50 / years.length}% - 8px)` } as React.CSSProperties}
          onChange={(e) => { setPlaying(false); set({ year: Number(e.target.value) }) }} />
        <div className="nums flex justify-between text-xs text-muted"><span>{years[0]}</span><span>{years[Math.floor(years.length / 2)]}</span><span>{years.at(-1)}</span></div>
      </div>
    </div>
  )
}
