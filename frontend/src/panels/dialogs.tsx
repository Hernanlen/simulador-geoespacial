import { useMutation, useQueryClient } from '@tanstack/react-query'
import { BellPlus, Link2, RefreshCw, Trash2 } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { api, payload } from '../lib/api'
import { dateText, num, signed } from '../lib/format'
import { useAreas, useMetaData, useNotifications, useSaved, useUser } from '../lib/queries'
import { useApp } from '../lib/store'
import type { Area, Scenario } from '../lib/types'
import { Button, Modal, Note, inputClass } from '../ui/controls'
import { describeSide } from './ComparePanel'

const close = () => useApp.getState().set({ dialog: null })
const field = 'mb-1 block text-[13px] font-medium'

export function AccountForm({ reason }: { reason?: string }) {
  const qc = useQueryClient()
  const [create, setCreate] = useState(false)
  const [f, setF] = useState({ name: '', email: '', password: '' })
  const send = useMutation({
    mutationFn: () => api(create ? '/auth/register' : '/auth/login', create ? f : { email: f.email, password: f.password }),
    onSuccess: () => qc.invalidateQueries(),
  })
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); send.mutate() }}>
      {reason && <p className="text-muted">{reason}</p>}
      {create && <label className="block"><span className={field}>Nombre</span><input required maxLength={80} autoComplete="name" className={inputClass} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>}
      <label className="block"><span className={field}>Correo</span><input required type="email" autoComplete="email" className={inputClass} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
      <label className="block"><span className={field}>Contraseña</span><input required type="password" minLength={8} autoComplete={create ? 'new-password' : 'current-password'} className={inputClass} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        {create && <span className="mt-1 block text-xs text-muted">Al menos 8 caracteres</span>}</label>
      {send.error && <Note tone="error">{send.error.message}</Note>}
      <Button type="submit" tone="solid" className="h-9 w-full" disabled={send.isPending}>{create ? 'Crear cuenta' : 'Iniciar sesión'}</Button>
      <button type="button" className="w-full text-center text-[13px] text-accent hover:underline" onClick={() => { setCreate(!create); send.reset() }}>{create ? 'Ya tengo cuenta' : 'Crear una cuenta'}</button>
    </form>
  )
}

function Gate({ reason, children }: { reason: string; children: ReactNode }) {
  const user = useUser()
  if (user.isPending) return null
  return user.data ? <>{children}</> : <AccountForm reason={reason} />
}

export function AccountDialog() {
  const user = useUser()
  const qc = useQueryClient()
  const out = useMutation({ mutationFn: () => api('/auth/logout', {}), onSuccess: () => { qc.clear(); close() } })
  return (
    <Modal title={user.data ? 'Tu cuenta' : 'Iniciar sesión'} onClose={close}>
      {user.data ? (
        <div className="space-y-4"><p><b className="block font-semibold">{user.data.name}</b><span className="text-muted">{user.data.email}</span></p><Button onClick={() => out.mutate()}>Cerrar sesión</Button></div>
      ) : <AccountForm />}
    </Modal>
  )
}

export function SavedDialog({ scenario }: { scenario: Scenario }) {
  return <Modal title="Escenarios guardados" onClose={close}><Gate reason="Inicia sesión para guardar escenarios y volver a ellos."><Saved scenario={scenario} /></Gate></Modal>
}

function Saved({ scenario }: { scenario: Scenario }) {
  const qc = useQueryClient()
  const meta = useMetaData()
  const { load, set } = useApp()
  const list = useSaved(true)
  const [name, setName] = useState('')
  const [copied, setCopied] = useState<number | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['scenarios'] })
  const save = useMutation({ mutationFn: () => api('/scenarios', { name, scenario: payload(scenario) }), onSuccess: () => { setName(''); refresh() } })
  const remove = useMutation({ mutationFn: (id: number) => api(`/scenarios/${id}`, undefined, 'DELETE'), onSuccess: refresh })
  const share = useMutation({
    mutationFn: async (id: number) => {
      const { share_id } = await api<{ share_id: string }>(`/scenarios/${id}/share`, {})
      await navigator.clipboard.writeText(`${location.origin}/?c=${share_id}`)
      return id
    },
    onSuccess: (id) => { setCopied(id); refresh() },
  })
  const unshare = useMutation({ mutationFn: (id: number) => api(`/scenarios/${id}/share`, undefined, 'DELETE'), onSuccess: () => { setCopied(null); refresh() } })
  const open = (p: Scenario): Scenario => ({ ...p, zone: p.zone?.type === 'place' ? { ...p.zone, name: 'Zona guardada' } : p.zone })
  return (
    <div className="space-y-4">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <input required maxLength={100} className={inputClass} placeholder="Nombre del escenario actual" aria-label="Nombre del escenario" value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" tone="solid" className="h-9" disabled={save.isPending || !name.trim()}>Guardar</Button>
      </form>
      {(save.error ?? share.error ?? remove.error) && <Note tone="error">{(save.error ?? share.error ?? remove.error)!.message}</Note>}
      {list.data?.length === 0 && <p className="text-muted">Aún no hay escenarios. Ponle un nombre al que estás viendo para guardarlo.</p>}
      <ul className="divide-y divide-line">
        {list.data?.map((s) => (
          <li key={s.id} className="py-3">
            <div className="flex items-baseline justify-between gap-2"><b className="truncate font-semibold">{s.name}</b><span className="nums shrink-0">{num(s.index, 1)}</span></div>
            <p className="text-[13px] text-muted">{meta.hazards[s.params.hazard].label}, {describeSide(s.params.year, Object.fromEntries(Object.entries(s.params.levers).filter(([k, v]) => v !== meta.levers[k as keyof typeof meta.levers].default)))}</p>
            <p className="text-xs text-muted">{dateText(s.created_at)}{s.dataset_version !== meta.dataset_version && '. Se calculó con una versión anterior de los datos'}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              <Button onClick={() => { load(open(s.params)); close() }}>Abrir</Button>
              <Button onClick={() => { set({ reference: { label: s.name, year: s.params.year, levers: s.params.levers }, compare: 'split', hazard: s.params.hazard }); close() }}>Comparar</Button>
              <Button onClick={() => share.mutate(s.id)}><Link2 size={14} />{copied === s.id ? 'Enlace copiado' : 'Copiar enlace'}</Button>
              {s.share_id && <Button tone="ghost" onClick={() => unshare.mutate(s.id)}>Dejar de compartir</Button>}
              <Button tone="ghost" className="w-8 px-0" aria-label={`Eliminar ${s.name}`} onClick={() => remove.mutate(s.id)}><Trash2 size={15} /></Button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function AlertsDialog({ scenario }: { scenario: Scenario }) {
  return <Modal title="Zonas de interés y alertas" onClose={close}><Gate reason="Inicia sesión para vigilar zonas y recibir avisos."><Alerts scenario={scenario} /></Gate></Modal>
}

function Alerts({ scenario }: { scenario: Scenario }) {
  const qc = useQueryClient()
  const areas = useAreas(true), news = useNotifications(true)
  const [name, setName] = useState('')
  const refresh = () => { qc.invalidateQueries({ queryKey: ['areas'] }); qc.invalidateQueries({ queryKey: ['notifications'] }) }
  const add = useMutation({ mutationFn: () => api('/areas', { name, zone: payload(scenario).zone }), onSuccess: () => { setName(''); refresh() } })
  const check = useMutation({ mutationFn: () => api<{ new: number }>('/alerts/check', {}), onSuccess: refresh })
  const read = useMutation({ mutationFn: () => api('/notifications/read', {}), onSuccess: refresh })
  const unread = news.data?.filter((n) => !n.read_at).length ?? 0
  return (
    <div className="space-y-5">
      {!!news.data?.length && (
        <div>
          <div className="mb-1 flex items-center justify-between"><h3 className="font-semibold">Avisos</h3>{unread > 0 && <Button tone="ghost" onClick={() => read.mutate()}>Marcar como leídos</Button>}</div>
          <ul className="space-y-1.5">{news.data.slice(0, 6).map((n) => <li key={n.id} className={n.read_at ? 'text-muted' : 'font-medium'}>{n.message} <span className="text-xs font-normal text-muted">{dateText(n.created_at)}</span></li>)}</ul>
        </div>
      )}
      <div>
        <h3 className="mb-1 font-semibold">Guardar zona</h3>
        {scenario.zone ? (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
            <input required maxLength={100} className={inputClass} placeholder="Nombre de la zona seleccionada" aria-label="Nombre de la zona" value={name} onChange={(e) => setName(e.target.value)} />
            <Button type="submit" tone="solid" className="h-9" disabled={add.isPending || !name.trim()}>Guardar</Button>
          </form>
        ) : <p className="text-muted">Busca un lugar o dibuja un área en el mapa, y vuelve aquí para guardarla.</p>}
        {add.error && <div className="mt-2"><Note tone="error">{add.error.message}</Note></div>}
      </div>
      {areas.data?.map((a) => <AreaCard key={a.id} area={a} onChange={refresh} />)}
      {!!areas.data?.some((a) => a.alerts.length) && (
        <div className="flex items-center justify-between gap-3 border-t border-line pt-3">
          <p className="text-[13px] text-muted">{check.data ? (check.data.new ? `${check.data.new} aviso(s) nuevo(s)` : 'Revisado: sin avisos nuevos') : 'Se revisan cada 6 horas con el pronóstico de Open-Meteo.'}</p>
          <Button disabled={check.isPending} onClick={() => check.mutate()}><RefreshCw size={14} className={check.isPending ? 'animate-spin' : ''} />Revisar ahora</Button>
        </div>
      )}
    </div>
  )
}

function AreaCard({ area, onChange }: { area: Area; onChange: () => void }) {
  const meta = useMetaData()
  const set = useApp((s) => s.set)
  const [variable, setVariable] = useState('rain_72h')
  const v = meta.alert_variables[variable]
  const [limit, setLimit] = useState(String(v.default))
  const add = useMutation({ mutationFn: () => api(`/areas/${area.id}/alerts`, { variable, threshold: Number(limit) }), onSuccess: onChange })
  const remove = useMutation({ mutationFn: (path: string) => api(path, undefined, 'DELETE'), onSuccess: onChange })
  return (
    <section className="border-t border-line pt-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="truncate font-semibold">{area.name}</h3>
        <span className="flex shrink-0 gap-1">
          <Button onClick={() => { set({ zone: { type: 'geometry', geometry: area.geometry, name: area.name }, cell: null }); close() }}>Ver</Button>
          <Button tone="ghost" className="w-8 px-0" aria-label={`Eliminar ${area.name}`} onClick={() => remove.mutate(`/areas/${area.id}`)}><Trash2 size={15} /></Button>
        </span>
      </div>
      <ul className="my-2 space-y-1 text-[13px]">
        {area.alerts.map((al) => {
          const m = meta.alert_variables[al.variable]
          return (
            <li key={al.id} className="flex items-center justify-between gap-2">
              <span>{m.label} desde {num(al.threshold)} {m.unit}
                <span className="block text-xs text-muted">{al.last_value === null ? 'Aún sin revisar' : `Ahora: ${num(al.last_value, 1)} ${m.unit}${al.firing ? ', sobre el umbral' : ''}`}</span></span>
              <Button tone="ghost" className="w-8 px-0" aria-label="Eliminar alerta" onClick={() => remove.mutate(`/alerts/${al.id}`)}><Trash2 size={14} /></Button>
            </li>
          )
        })}
      </ul>
      <form className="grid grid-cols-[1fr_4.5rem_auto] gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
        <select className={`${inputClass} min-w-0`} aria-label="Variable" value={variable} onChange={(e) => { setVariable(e.target.value); setLimit(String(meta.alert_variables[e.target.value].default)) }}>
          {Object.entries(meta.alert_variables).map(([k, m]) => <option key={k} value={k}>{m.label} ({m.unit})</option>)}
        </select>
        <input type="number" required min={v.min} max={v.max} className={inputClass} aria-label={`Umbral en ${v.unit}`} value={limit} onChange={(e) => setLimit(e.target.value)} />
        <Button type="submit" className="h-9" disabled={add.isPending}><BellPlus size={15} />Añadir</Button>
      </form>
      {add.error && <div className="mt-2"><Note tone="error">{add.error.message}</Note></div>}
    </section>
  )
}

export function MethodDialog() {
  const meta = useMetaData()
  return (
    <Modal title="Cómo se calcula y con qué datos" onClose={close} wide>
      <div className="space-y-6">
        <section className="space-y-2">
          <p>La región se divide en celdas de {meta.region.cell_m} m. Cada índice va de 0 a 100 y es una suma ponderada de factores entre 0 y 1, por eso se puede decir exactamente cuántos puntos aporta cada uno.</p>
          <p>El índice señala dónde se juntan condiciones favorables al riesgo. No es una probabilidad de que ocurra un evento.</p>
        </section>
        <section>
          <h3 className="mb-2 font-semibold">Pesos de cada factor</h3>
          <div className="grid gap-x-6 gap-y-4 sm:grid-cols-3">
            {Object.entries(meta.hazards).map(([h, x]) => (
              <div key={h}><p className="mb-1 font-medium">{x.label}</p>
                <dl className="text-[13px]">{Object.entries(x.weights).map(([k, w]) => <div key={k} className="flex justify-between gap-2"><dt className="text-muted">{x.factors[k]}</dt><dd className="nums">{num(w * 100)} %</dd></div>)}</dl></div>
            ))}
          </div>
        </section>
        <section>
          <h3 className="font-semibold">Qué tan bien coincide con la realidad</h3>
          <p className="mb-2 text-[13px] text-muted">AUC: 0,5 es azar y 1 es perfecto. Spearman: 0 es sin relación y 1 es el mismo orden.</p>
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-muted"><tr><th className="pb-1 font-normal">Referencia</th><th className="pb-1 text-right font-normal">Acierto</th><th className="hidden pb-1 pl-4 text-right font-normal sm:table-cell">Punto de comparación</th></tr></thead>
            <tbody>{meta.validation.map((v) => (
              <tr key={v.hazard + v.reference} className="border-t border-line align-top">
                <td className="py-2 pr-3"><b className="font-medium">{meta.hazards[v.hazard].label}: {v.reference}</b><span className="block text-muted">{v.note}</span></td>
                <td className="nums whitespace-nowrap py-2 text-right">{v.metric} {v.value < 0 ? signed(v.value, 2) : num(v.value, 2)}{v.interval && <span className="block text-xs text-muted">{num(v.interval[0], 2)} a {num(v.interval[1], 2)}</span>}</td>
                <td className="nums hidden py-2 pl-4 text-right sm:table-cell">{v.baseline ? <>{num(v.baseline.value, 2)}<span className="block text-xs text-muted">{v.baseline.label}</span></> : <span className="text-muted">{v.metric === 'AUC' ? '0,50' : '0,00'}</span>}</td>
              </tr>))}</tbody>
          </table>
        </section>
        <section>
          <h3 className="mb-1 font-semibold">Fuentes</h3>
          <p className="mb-2 text-[13px] text-muted">Versión de los datos: <code>{meta.dataset_version}</code></p>
          <ul className="divide-y divide-line">
            {meta.sources.map((s) => (
              <li key={s.key} className="py-2 text-[13px]"><a className="font-medium text-accent hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.name}</a>
                <span className="block text-muted">{s.provider}. {s.resolution}, {s.period}. {s.license}.{s.notes && ` ${s.notes}`}</span>
                <span className="text-xs text-muted">Descargado el {dateText(s.retrieved_at)}, huella <code>{s.sha256.slice(0, 12)}</code></span></li>
            ))}
          </ul>
        </section>
      </div>
    </Modal>
  )
}
