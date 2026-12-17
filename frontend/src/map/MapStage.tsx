import { Layers, Loader2, Mountain, Satellite } from 'lucide-react'
import type { Map as MapLibre } from 'maplibre-gl'
import { useEffect, useMemo, useState } from 'react'
import { DIVERGING, LEVEL_COLORS, type Paint, RAMPS, diffLimit } from '../lib/colors'
import { num, signed } from '../lib/format'
import type { Raster } from '../lib/projection'
import { useLayerValues, useMetaData, useOverlays } from '../lib/queries'
import { type Variable, useApp } from '../lib/store'
import type { CellValues, Simulation } from '../lib/types'
import { Button, Segmented, cx } from '../ui/controls'
import { Tour } from '../panels/Tour'
import { type DataLayer, GeoMap } from './GeoMap'

const LEVELS = ['Muy bajo', 'Bajo', 'Medio', 'Alto', 'Muy alto']
const VARIABLES: { value: Variable; label: string; title: string }[] = [
  { value: 'index', label: 'Índice', title: 'Condiciones favorables al riesgo, de 0 a 100' },
  { value: 'delta', label: 'Cambio', title: 'Diferencia frente a la situación base del mismo año' },
  { value: 'priority', label: 'Prioridad', title: 'Índice combinado con población y tiempo al hospital' },
  { value: 'sd', label: 'Incertidumbre', title: 'Cuánto puede variar el índice por errores en datos y pesos' },
]

/** Mantiene dos mapas en la misma vista. */
function useSync(a: MapLibre | null, b: MapLibre | null) {
  useEffect(() => {
    if (!a || !b) return
    let busy = false
    const link = (from: MapLibre, to: MapLibre) => () => {
      if (busy) return
      busy = true
      to.jumpTo({ center: from.getCenter(), zoom: from.getZoom(), bearing: from.getBearing(), pitch: from.getPitch() })
      busy = false
    }
    const ab = link(a, b), ba = link(b, a)
    ba()
    a.on('move', ab)
    b.on('move', ba)
    return () => { a.off('move', ab); b.off('move', ba) }
  }, [a, b])
}

export function MapStage({ raster, current, reference, labels, busy }: {
  raster: Raster; current?: Simulation; reference?: Simulation; labels: [string, string]; busy: boolean
}) {
  const meta = useMetaData()
  const app = useApp()
  const { variable, compare, set, year } = app
  const [mapA, setMapA] = useState<MapLibre | null>(null)
  const [mapB, setMapB] = useState<MapLibre | null>(null)
  useSync(mapA, mapB)

  const keys = Object.keys(app.layers)
  const results = useLayerValues(keys, year)
  const stamp = results.map((r) => r.dataUpdatedAt).join()
  const layers = useMemo<DataLayer[]>(() => keys.flatMap((key, i) => {
    const values = results[i].data
    const m = meta.layers[key]
    return values ? [{ key, values, opacity: app.layers[key], paint: { kind: 'ramp', ramp: m.ramp, domain: m.domain } as Paint }] : []
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [app.layers, stamp, meta])

  const overKeys = Object.keys(meta.overlays)
  const active = overKeys.filter((k) => app.overlays[k])
  const overData = useOverlays(active)
  const overStamp = overData.map((r) => r.dataUpdatedAt).join()
  const overlays = useMemo(() => Object.fromEntries(overKeys.map((k) => [k, overData[active.indexOf(k)]?.data])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [app.overlays, overStamp])

  const difference = useMemo(() => compare === 'diff' && current && reference
    ? current.values.index.map((v, i) => v - reference.values.index[i]) : undefined, [compare, current, reference])

  const values = compare === 'diff' ? difference : current?.values[variable]
  const diverging = compare === 'diff' || variable === 'delta'
  const limit = useMemo(() => (diverging ? diffLimit(values) : 0), [diverging, values])
  const paint = useMemo<Paint>(() => diverging ? { kind: 'diff', limit }
    : variable === 'sd' ? { kind: 'ramp', ramp: 'mono', domain: [0, 12] } : { kind: 'levels' }, [diverging, variable, limit])

  const tooltipFor = (vals: CellValues | undefined) => (id: number) => {
    const name = compare === 'diff' ? 'Diferencia B − A' : VARIABLES.find((v) => v.value === variable)!.label
    const v = vals?.[id] ?? 0
    const lines = [`${name}: ${diverging ? signed(v) : num(v, 1)}${!diverging && variable === 'index' ? ` (${LEVELS[Math.min(Math.floor(v / 20), 4)].toLowerCase()})` : ''}`]
    for (const l of layers) lines.push(`${meta.layers[l.key].label}: ${num(l.values[id], l.paint.kind === 'ramp' && l.paint.domain[1] <= 1 ? 2 : 0)} ${meta.layers[l.key].unit}`)
    return lines.join('\n')
  }
  const common = { meta, raster, paint, layers, overlays, outline: current?.summary.zone.outline ?? null }
  const split = compare === 'split'

  return (
    <div className="relative size-full min-h-0 bg-[#e3e8ec]">
      <div className={cx('absolute inset-0 grid', split ? 'grid-cols-2 gap-0.5 bg-ink' : 'grid-cols-1')}>
        {split && (
          <div className="relative">
            <GeoMap {...common} values={reference?.values[variable]} onReady={setMapA} tooltip={tooltipFor(reference?.values[variable])} />
            <Tag side="A" text={labels[0]} />
          </div>
        )}
        <div className="relative">
          <GeoMap {...common} values={values} top={compare === 'off' ? current?.summary.top : undefined} controls
            onReady={setMapB} tooltip={tooltipFor(values)} />
          {split && <Tag side="B" text={labels[1]} />}
        </div>
      </div>

      <div className="absolute left-3 top-3 z-10 flex max-w-[calc(100%-5rem)] flex-wrap items-start gap-2">
        <Segmented label="Qué muestra el mapa" value={variable} onChange={(v) => set({ variable: v })} className="!bg-surface shadow-[0_0_0_1px_rgb(16_38_63/.14)]"
          options={VARIABLES.map((v) => ({ ...v, disabled: compare === 'diff' }))} />
        <LayersMenu />
        <Button active={app.base === 'satellite'} onClick={() => set({ base: app.base === 'satellite' ? 'streets' : 'satellite' })}><Satellite size={15} />Satélite</Button>
        <Button active={app.relief} onClick={() => set({ relief: !app.relief })}><Mountain size={15} />3D</Button>
        {busy && <span className="flex h-8 items-center gap-1.5 rounded-md bg-surface px-2.5 text-[13px] text-muted ring-1 ring-line"><Loader2 size={14} className="animate-spin" />Calculando</span>}
      </div>

      {app.draw && (
        <div className="absolute left-1/2 top-16 z-10 flex -translate-x-1/2 items-center gap-3 rounded-md bg-ink py-1.5 pl-3 pr-1.5 text-[13px] text-white">
          {app.draw === 'circle' ? 'Haz clic en el centro y otra vez para fijar el radio' : 'Haz clic en cada vértice; doble clic para terminar'}
          <button type="button" className="rounded bg-white/15 px-2 py-1 hover:bg-white/25" onClick={() => set({ draw: null })}>Cancelar</button>
        </div>
      )}

      {app.tour && <Tour />}

      <div className={cx('absolute left-3 z-10 max-w-[calc(100%-6rem)] space-y-2 rounded-md bg-surface/95 px-3 py-2.5 text-xs ring-1 ring-line', app.tour ? 'bottom-40 max-lg:hidden' : 'bottom-3 lg:bottom-9')}>
        <RiskLegend paint={paint} variable={variable} diff={compare === 'diff'} />
        {keys.map((k) => {
          const m = meta.layers[k]
          return (
            <div key={k}>
              <p className="mb-1 font-medium">{m.label}{m.yearly ? `, ${year}` : ''}</p>
              <div className="h-2 w-52 rounded-sm" style={{ background: `linear-gradient(to right, ${(RAMPS[m.ramp] ?? RAMPS.mono).join()})` }} />
              <div className="nums flex w-52 justify-between text-muted"><span>{num(m.domain[0], m.domain[1] <= 1 ? 2 : 0)}</span><span>{num(m.domain[1], m.domain[1] <= 1 ? 2 : 0)} {m.unit}{m.open && ' o más'}</span></div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function Tag({ side, text }: { side: string; text: string }) {
  return (
    <p className="absolute left-3 top-14 z-10 flex max-w-[calc(100%-5rem)] items-center gap-2 rounded-md bg-surface/95 px-2.5 py-1.5 text-[13px] ring-1 ring-line">
      <b className="grid size-5 shrink-0 place-items-center rounded bg-ink text-xs text-white">{side}</b><span className="truncate">{text}</span>
    </p>
  )
}

function RiskLegend({ paint, variable, diff }: { paint: Paint; variable: Variable; diff: boolean }) {
  if (paint.kind === 'levels') {
    return (
      <div>
        <p className="mb-1 font-medium">{variable === 'priority' ? 'Prioridad de atención' : 'Índice de riesgo'}</p>
        <div className="flex">
          {LEVEL_COLORS.map((c, i) => (
            <div key={c} className="w-14"><div className="h-2.5 border-r-2 border-surface" style={{ background: c }} /><span className="text-muted">{LEVELS[i]}</span></div>
          ))}
        </div>
      </div>
    )
  }
  const gradient = paint.kind === 'diff' ? [DIVERGING.less, DIVERGING.mid, DIVERGING.more] : RAMPS.mono
  return (
    <div>
      <p className="mb-1 font-medium">{diff ? 'Diferencia del índice, B menos A' : paint.kind === 'diff' ? 'Cambio frente a la base, en puntos' : 'Desviación del índice, en puntos'}</p>
      <div className="h-2.5 w-60 rounded-sm" style={{ background: `linear-gradient(to right, ${gradient.join()})` }} />
      <div className="nums flex w-60 justify-between text-muted">
        {paint.kind === 'diff' ? <><span>−{paint.limit} baja</span><span>0</span><span>+{paint.limit} sube</span></> : <><span>0 más seguro</span><span>12 menos seguro</span></>}
      </div>
    </div>
  )
}

function LayersMenu() {
  const meta = useMetaData()
  const { layers, overlays, riskOpacity, set } = useApp()
  const [open, setOpen] = useState(false)
  const count = Object.keys(layers).length + Object.values(overlays).filter(Boolean).length
  const groups = [...new Set(Object.values(meta.layers).map((l) => l.group))]
  const opacity = (label: string, value: number, onChange: (v: number) => void) => (
    <input type="range" className="slider !w-24" min={0} max={1} step={0.05} value={value} aria-label={`Opacidad de ${label}`}
      style={{ '--a': '0%', '--b': `${value * 100}%` } as React.CSSProperties} onChange={(e) => onChange(Number(e.target.value))} />
  )
  return (
    <div className="relative" onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
      <Button active={open || count > 0} aria-expanded={open} onClick={() => setOpen(!open)}><Layers size={15} />Capas{count > 0 && ` (${count})`}</Button>
      {open && (
        <div className="absolute left-0 top-10 z-20 max-h-[min(32rem,60vh)] w-80 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-lg bg-surface p-3 shadow-[0_8px_28px_rgb(16_38_63/.18)] ring-1 ring-line">
          <div className="flex h-8 items-center justify-between"><span className="font-medium">Resultado del simulador</span>{opacity('el resultado', riskOpacity, (v) => set({ riskOpacity: v }))}</div>
          {groups.map((g) => (
            <fieldset key={g} className="mt-2 border-t border-line pt-2">
              <legend className="float-left mb-1 w-full text-xs text-muted">{g}</legend>
              <div className="clear-both">
                {Object.entries(meta.layers).filter(([, l]) => l.group === g).map(([k, l]) => (
                  <div key={k} className="flex h-8 items-center justify-between gap-2">
                    <label className="flex items-center gap-2">
                      <input type="checkbox" className="size-4 accent-accent" checked={k in layers} onChange={(e) => {
                        const next = { ...layers }
                        if (e.target.checked) next[k] = 0.8
                        else delete next[k]
                        // Una capa queda oculta bajo el resultado si este sigue opaco.
                        set({ layers: next, ...(e.target.checked && riskOpacity > 0.4 && { riskOpacity: 0 }), ...(!Object.keys(next).length && riskOpacity === 0 && { riskOpacity: 0.75 }) })
                      }} />
                      {l.label}
                    </label>
                    {k in layers && opacity(l.label, layers[k], (v) => set({ layers: { ...layers, [k]: v } }))}
                  </div>
                ))}
              </div>
            </fieldset>
          ))}
          <fieldset className="mt-2 border-t border-line pt-2">
            <legend className="float-left mb-1 w-full text-xs text-muted">Referencias</legend>
            <div className="clear-both">
              {Object.entries(meta.overlays).map(([k, label]) => (
                <label key={k} className="flex h-8 items-center gap-2">
                  <input type="checkbox" className="size-4 accent-accent" checked={!!overlays[k]} onChange={(e) => set({ overlays: { ...overlays, [k]: e.target.checked } })} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
        </div>
      )}
    </div>
  )
}
