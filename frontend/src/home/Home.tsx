import { ChevronUp, Compass } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { num } from '../lib/format'
import { openPanel } from '../lib/panel'
import { useMetaData, useZones } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Zone, ZoneKind } from '../lib/types'
import { Button, inputClass } from '../ui/controls'
import { FlagHoist } from '../ui/flags'
import { Scene } from './Scene'
import { SituationBoard } from './SituationBoard'
import { ZoneLog } from './ZoneLog'

const GOALS: [string, string][] = [
  ['Reunir lo que está disperso', 'Relieve, lluvia, vegetación, ciudad, población, vías y hospitales, de fuentes abiertas, en un solo mapa y con los mismos criterios.'],
  ['Probar antes de que pase', 'Cambiar la lluvia, la temperatura o el crecimiento de la ciudad y ver al momento qué zonas empeoran.'],
  ['Explicar cada cifra', 'Mostrar cuánto aporta cada factor y qué tan firme es el resultado, en lugar de entregar un número sin razones.'],
  ['Ayudar a decidir por dónde empezar', 'Ordenar las zonas por riesgo, por la gente que vive en ellas y por lo lejos que queda un hospital.'],
  ['Dejar rastro', 'Cada cálculo lleva su versión de datos y su huella: otra persona puede repetirlo y obtener lo mismo.'],
]
const STEPS: [string, string][] = [
  ['Elige un riesgo y una zona', 'Busca un barrio, un municipio o una provincia. También puedes dibujar el área sobre el mapa.'],
  ['Cambia una condición', 'Mueve un control, elige una situación ya preparada o pídeselo a Lana con tus palabras.'],
  ['Lee la causa y el margen', 'Al lado del mapa está qué cambió, por qué, dónde se concentra y cuánta confianza tiene.'],
  ['Llévate el informe', 'Descarga un PDF de esa situación o uno completo de la zona. Los datos salen en CSV y GeoJSON.'],
]
const CAN = ['Compara lugares y situaciones con las mismas reglas.', 'Dice qué factor pesa más en cada resultado.', 'Muestra el rango probable y avisa cuando extrapola.', 'Publica cómo le fue frente a referencias externas.']
const CANNOT = ['No pronostica ni dice cuándo ocurrirá algo.', 'No distingue una casa: cada celda mide 500 m.', 'No reemplaza un estudio geotécnico ni una alerta oficial.', 'No cubre inundaciones, ni llega al mismo detalle fuera de la ciudad.']

const anchor = (id: string) => (e: React.MouseEvent) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' }) }
const H2 = 'display text-3xl font-semibold leading-[1.15] sm:text-[2.6rem]'
const WRAP = 'mx-auto max-w-6xl px-5 sm:px-8'

export function Home() {
  const meta = useMetaData()
  const year = meta.region.years.at(-1)!
  const set = useApp((s) => s.set)
  const zones = useZones(year)
  const [zone, setZone] = useState<Zone | null>(null)
  const count = (k: ZoneKind) => (zones.data ? num(zones.data.filter((z) => z.kind === k).length) : '…')
  const area = meta.region.cells * (meta.region.cell_m / 1000) ** 2
  const options = useMemo(() => {
    const pick = (k: ZoneKind) => (zones.data ?? []).filter((z) => z.kind === k).sort((a, b) => a.name.localeCompare(b.name, 'es', { numeric: true }))
    return [['Provincias', pick('provincia')], ['Municipios', pick('municipio')], ['Macrodistritos de La Paz', pick('macrodistrito')], ['Distritos de El Alto', pick('distrito')]] as const
  }, [zones.data])
  // En la portada Lana va en el barco; el botón flotante aparece al bajar.
  const hero = useRef<HTMLElement>(null)
  useEffect(() => {
    const watch = new IntersectionObserver(([e]) => set({ aboard: e.intersectionRatio > 0.3 }), { threshold: [0, 0.3, 0.6] })
    watch.observe(hero.current!)
    return () => watch.disconnect()
  }, [set])
  const tour = () => { set({ tour: { leg: 'provincias', step: 0, playing: true } }); openPanel() }

  return (
    <div className="bg-surface pb-14">
      <header className="fixed inset-x-0 top-0 z-20 bg-deep text-white">
        <div className="flex h-12 items-center justify-between gap-4 px-4 sm:px-6">
          <a href="#inicio" onClick={anchor('inicio')} className="flex items-center gap-3"><FlagHoist size={17} /><span className="display hidden text-[16px] font-semibold sm:inline">Observatorio de riesgos</span></a>
          <nav aria-label="Secciones" className="hidden gap-5 text-[13.5px] text-white/80 md:flex">
            {[['objetivos', 'Objetivos'], ['indicaciones', 'Cómo se usa'], ['situaciones', 'Situaciones e informes'], ['zonas', 'Zonas'], ['limites', 'Límites']].map(([id, t]) => <a key={id} href={`#${id}`} onClick={anchor(id)} className="hover:text-white">{t}</a>)}
          </nav>
          <Button tone="buoy" onClick={openPanel}>Abrir observatorio</Button>
        </div>
      </header>

      <section id="inicio" ref={hero} className="relative flex min-h-[max(44rem,calc(100dvh-3.25rem))] overflow-hidden bg-[linear-gradient(#0f3657,#236a92_58%,#8fc3d6_82%,#dcedf1_90%)] pt-12 text-white sm:min-h-[max(38rem,calc(100dvh-3.25rem))] sm:bg-[linear-gradient(#0f3657,#236a92_44%,#8fc3d6_70%,#dcedf1_80%)]">
        <Scene onLana={() => set({ lana: true })} />
        <div className={`${WRAP} relative w-full pt-[7dvh]`}>
          <h1 className="display max-w-[17ch] text-[2.5rem] font-bold leading-[1.1] sm:text-6xl">Conoce el riesgo antes de que llegue el temporal</h1>
          <p className="mt-5 max-w-[34rem] text-base leading-relaxed text-white/90 sm:text-[17px]">Un observatorio abierto del departamento de La Paz para ver dónde se juntan las condiciones de un deslizamiento, una sequía o una temporada de calor, y probar qué cambiaría si llueve más, falta agua o crece la ciudad.</p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Button tone="buoy" className="!h-11 !px-5 !text-[15px]" onClick={openPanel}>Abrir el observatorio</Button>
            <Button className="!h-11 !bg-white/10 !px-5 !text-[15px] text-white !ring-white/50 hover:!bg-white/20" onClick={tour}><Compass size={17} />Recorrer las zonas</Button>
            <Button tone="ghost" className="!h-11 !px-3 !text-[15px] !text-white max-sm:!px-1 underline decoration-white/50 underline-offset-4 hover:!bg-white/10" onClick={() => set({ lana: true })}>Preguntarle a Lana</Button>
          </div>
        </div>
      </section>

      <section id="objetivos" className={`${WRAP} grid scroll-mt-12 gap-x-14 gap-y-8 py-16 sm:py-20 lg:grid-cols-[1fr_1.35fr]`}>
        <div>
          <h2 className={H2}>Para qué existe</h2>
          <p className="mt-4 max-w-md text-[15px] leading-relaxed text-muted">La Paz vive sobre laderas, bebe de represas y glaciares, y crece cada año. La información para entenderlo es pública, pero está repartida en decenas de sitios y formatos. Este proyecto la junta y la pone a responder preguntas.</p>
          <dl className="mt-7 grid max-w-sm grid-cols-2 gap-x-8 gap-y-5">
            {[[num(area), 'km² analizados'], [count('provincia'), 'provincias'], [count('municipio'), 'municipios'], [num(meta.region.years.length), `años, ${meta.region.years[0]} a ${year}`]].map(([v, k]) => (
              <div key={k} className="flex flex-col-reverse"><dt className="text-[13px] text-muted">{k}</dt><dd className="display text-[2.6rem] font-semibold leading-none">{v}</dd></div>
            ))}
          </dl>
        </div>
        <ul>{GOALS.map(([t, d]) => <li key={t} className="grid gap-x-6 border-t border-line py-4 sm:grid-cols-[12.5rem_1fr]"><h3 className="text-[15px] font-semibold">{t}</h3><p className="text-[14.5px] leading-relaxed text-muted">{d}</p></li>)}</ul>
      </section>

      <section id="indicaciones" className="scroll-mt-12 bg-sky/55 py-16 sm:py-20">
        <div className={WRAP}>
          <h2 className={H2}>Cómo se usa</h2>
          <ol className="relative mt-9 grid gap-x-8 gap-y-7 sm:grid-cols-2 lg:grid-cols-4">
            <svg aria-hidden viewBox="0 0 1000 40" preserveAspectRatio="none" className="absolute inset-x-0 top-0 hidden h-10 w-full overflow-visible lg:block"><path d="M16 20C130-12 160 52 262 20S420-8 512 20s150 34 250 0 140-18 238-4" fill="none" stroke="#17629a" strokeWidth="2" strokeDasharray="7 7" vectorEffect="non-scaling-stroke" /></svg>
            {STEPS.map(([t, d], i) => (
              <li key={t} className="relative"><span className="display grid size-10 place-items-center rounded-full bg-signal text-lg font-bold text-white ring-4 ring-white">{i + 1}</span>
                <h3 className="mt-3 text-base font-semibold">{t}</h3><p className="mt-1 text-[14.5px] leading-relaxed text-ink/75">{d}</p></li>
            ))}
          </ol>
        </div>
      </section>

      <section id="situaciones" className={`${WRAP} scroll-mt-12 py-16 sm:py-20`}>
        <div className="mb-7 flex flex-wrap items-end justify-between gap-x-10 gap-y-4">
          <div className="max-w-2xl"><h2 className={H2}>Seis situaciones, seis informes</h2><p className="mt-3 text-[15px] leading-relaxed text-muted">Elige una zona y compara qué pasaría en cada caso. Cada situación tiene su propio PDF, con mapas, causas, puntos críticos y una lista de qué revisar en terreno.</p></div>
          <label className="block w-full max-w-72 text-[13px] font-medium">Zona
            <select className={`${inputClass} mt-1 !text-sm`} value={zone?.type === 'place' ? zone.id : ''} onChange={(e) => {
              const z = zones.data?.find((x) => x.id === Number(e.target.value))
              setZone(z ? { type: 'place', id: z.id, name: z.name } : null)
            }}>
              <option value="">Todo el departamento</option>
              {options.map(([g, list]) => <optgroup key={g} label={g}>{list.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</optgroup>)}
            </select></label>
        </div>
        <SituationBoard year={year} zone={zone} />
      </section>

      <section id="zonas" className="scroll-mt-12 bg-plane py-16 sm:py-20">
        <div className={WRAP}>
          <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-2xl"><h2 className={H2}>Del altiplano a la Amazonía</h2><p className="mt-3 text-[15px] leading-relaxed text-muted">Índice medio de cada zona con las condiciones de {year}. Ordena por riesgo, abre una en el mapa o descarga su informe. El recorrido las visita una por una.</p></div>
            <Button tone="solid" className="!h-10 !px-4" onClick={tour}><Compass size={16} />Iniciar recorrido</Button>
          </div>
          <div className="rounded-xl bg-surface p-4 ring-1 ring-line sm:p-5"><ZoneLog year={year} /></div>
        </div>
      </section>

      <section id="limites" className="scroll-mt-12 bg-deep py-16 text-white sm:py-20">
        <div className={`${WRAP} grid gap-10 lg:grid-cols-[1fr_1.35fr]`}>
          <div><h2 className={H2}>Hasta dónde llega</h2><p className="mt-4 max-w-md text-[15px] leading-relaxed text-white/75">El índice ordena lugares según lo favorables que son sus condiciones. Sirve para saber dónde mirar primero, no para dar por seguro un lugar.</p>
            <Button className="mt-5 !h-10 !bg-transparent !px-4 text-white !ring-white/40 hover:!bg-white/10" onClick={() => set({ dialog: 'method' })}>Ver método, validación y {meta.sources.length} fuentes</Button></div>
          <div className="grid gap-x-10 gap-y-7 sm:grid-cols-2">
            {([['Lo que sí hace', CAN], ['Lo que no hace', CANNOT]] as const).map(([t, list]) => <div key={t}><h3 className="text-base font-semibold">{t}</h3><ul className="mt-2">{list.map((x) => <li key={x} className="border-t border-white/15 py-2.5 text-[14.5px] text-white/80">{x}</li>)}</ul></div>)}
          </div>
        </div>
      </section>
      <footer className={`${WRAP} py-7 text-[13px] text-muted`}>Datos {meta.dataset_version}, modelo {meta.model_version}. Mapas con datos de OpenStreetMap, Copernicus, NASA, CHIRPS y otras fuentes abiertas. Las situaciones son supuestos para explorar.</footer>
    </div>
  )
}

/** Borde del panel cuando está cerrado: se ve que hay algo que subir. */
export function PanelTab() {
  const meta = useMetaData()
  const { hazard, zone, year } = useApp()
  return (
    <button type="button" onClick={openPanel} aria-label="Abrir el observatorio de riesgos"
      className="group fixed inset-x-0 bottom-0 z-20 flex h-13 items-center justify-center gap-3 rounded-t-2xl bg-surface px-4 shadow-[0_-6px_28px_rgb(11_28_48/.28)] transition-[height] hover:h-15">
      <i className="absolute top-1.5 h-1 w-10 rounded-full bg-line" />
      <ChevronUp size={18} className="text-accent transition-transform group-hover:-translate-y-0.5" /><span className="display text-[16.5px] font-semibold">Observatorio de riesgos</span>
      <span className="hidden truncate text-[13px] text-muted sm:inline">{meta.hazards[hazard].label}, {zone ? (zone.type === 'place' ? zone.name : 'zona dibujada') : meta.region.name}, {year}</span>
    </button>
  )
}
