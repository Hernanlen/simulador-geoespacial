import { useQueryClient } from '@tanstack/react-query'
import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { Home, PanelTab } from './home/Home'
import { SituationBoard } from './home/SituationBoard'
import { api } from './lib/api'
import { closePanel, openPanel, usePanel } from './lib/panel'
import { MetaContext, useCurrentScenario, useMeta, useMetaData } from './lib/queries'
import { decodeScenario, relevantLevers, useApp } from './lib/store'
import type { Scenario } from './lib/types'
import { LanaDock } from './panels/LanaChat'
import { AccountDialog, AlertsDialog, MethodDialog, SavedDialog } from './panels/dialogs'
import { Lana } from './ui/Lana'
import { Button, Modal, Note, cx } from './ui/controls'

// El mapa pesa: se descarga al abrir el panel por primera vez.
const Observatory = lazy(() => import('./Observatory'))

export default function App() {
  const meta = useMeta()
  const qc = useQueryClient()
  if (meta.error) {
    return (
      <main className="grid min-h-dvh place-items-center p-6">
        <div className="max-w-md space-y-3"><h1 className="text-lg font-semibold">No se pudo abrir el observatorio</h1><Note tone="error">{meta.error.message}</Note><Button tone="solid" onClick={() => qc.refetchQueries({ queryKey: ['meta'] })}>Reintentar</Button></div>
      </main>
    )
  }
  if (!meta.data) return <main className="grid min-h-dvh place-content-center justify-items-center gap-2 bg-sky text-ink"><Lana width={110} height={130} mood="thinking" /><p>Cargando los datos</p></main>
  return <MetaContext value={meta.data}><Shell /></MetaContext>
}

/** Un enlace compartido carga su escenario y abre el panel. */
function useLinkedScenario() {
  const meta = useMetaData()
  const load = useApp((s) => s.load)
  const [message, setMessage] = useState('')
  useEffect(() => {
    const q = new URLSearchParams(location.search)
    const short = q.get('c'), long = q.get('e')
    if (!short && !long) return
    const apply = (s: Scenario | null) => {
      if (!s || !meta.region.years.includes(s.year)) return setMessage('El enlace no contiene un escenario válido.')
      load({ ...s, levers: relevantLevers(s.levers, s.hazard, meta), zone: s.zone?.type === 'place' ? { ...s.zone, name: s.zone.name ?? 'Zona compartida' } : s.zone })
    }
    history.replaceState(null, '', location.pathname)
    openPanel()
    if (short) api<{ params: Scenario }>(`/shared/${encodeURIComponent(short)}`).then((r) => apply(r.params)).catch(() => setMessage('Este enlace ya no está disponible.'))
    else apply(decodeScenario(long!))
  }, [load, meta])
  return message
}

function Shell() {
  const open = usePanel()
  const linkError = useLinkedScenario()
  const { dialog } = useApp()
  const [mounted, setMounted] = useState(open)
  const panel = useRef<HTMLElement>(null)
  const before = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (open) {
      setMounted(true)
      before.current = document.activeElement as HTMLElement | null
      document.documentElement.style.overflow = 'hidden'
      panel.current?.focus({ preventScroll: true })
    } else {
      document.documentElement.style.overflow = ''
      before.current?.focus({ preventScroll: true })
      useApp.setState({ tour: null, draw: null })
    }
  }, [open])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const s = useApp.getState(), el = e.target as HTMLElement
      if (e.key !== 'Escape' || e.defaultPrevented || s.dialog || s.draw || s.lana || el.matches('input, textarea, select')) return
      if (s.cell !== null) s.set({ cell: null })
      else closePanel()
    }
    if (!open) return
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [open])

  return (
    <>
      <div inert={open}><Home /></div>
      {!open && <PanelTab />}
      <button type="button" tabIndex={-1} aria-hidden onClick={closePanel}
        className={cx('fixed inset-0 z-20 bg-deep/55 transition-opacity duration-500', open ? 'opacity-100' : 'pointer-events-none opacity-0')} />
      <section ref={panel} tabIndex={-1} role="dialog" aria-label="Observatorio de riesgos" inert={!open}
        className={cx('fixed inset-x-0 bottom-0 top-8 z-30 overflow-hidden rounded-t-2xl bg-surface shadow-[0_-12px_50px_rgb(11_28_48/.4)] outline-none transition-[transform,visibility] duration-500 ease-[cubic-bezier(.22,.8,.24,1)] lg:top-12',
          open ? 'visible translate-y-0' : 'invisible translate-y-full')}>
        {mounted && <Suspense fallback={<div className="grid h-full place-content-center justify-items-center gap-2 text-muted"><Lana width={96} height={114} mood="thinking" />Cargando el mapa</div>}><Observatory linkError={linkError} /></Suspense>}
      </section>
      <LanaDock docked={open} />
      {dialog && <Dialogs />}
    </>
  )
}

function Dialogs() {
  const { dialog, set } = useApp()
  const scenario = useCurrentScenario()
  if (dialog === 'method') return <MethodDialog />
  if (dialog === 'account') return <AccountDialog />
  if (dialog === 'saved') return <SavedDialog scenario={scenario} />
  if (dialog === 'alerts') return <AlertsDialog scenario={scenario} />
  const zone = scenario.zone
  const name = !zone ? 'toda la región' : zone.type === 'place' ? zone.name : 'la zona dibujada'
  return <Modal wide title={`Situaciones e informes: ${name}`} onClose={() => set({ dialog: null })}><SituationBoard year={scenario.year} zone={zone} onOpen={() => set({ dialog: null })} /></Modal>
}
