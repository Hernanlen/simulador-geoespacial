import { useSyncExternalStore } from 'react'

// El observatorio es un panel sobre la página de inicio. Su estado es la dirección: funciona el
// botón «atrás» y se puede enlazar directamente.
export const PANEL_HASH = '#observatorio'
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((f) => f())
addEventListener('hashchange', notify)
addEventListener('popstate', notify)

export const isOpen = () => location.hash === PANEL_HASH
export function openPanel() {
  if (isOpen()) return
  history.pushState(null, '', PANEL_HASH)
  notify()
}
export function closePanel() {
  if (!isOpen()) return
  history.pushState(null, '', location.pathname + location.search)
  notify()
}
export const usePanel = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f) }, isOpen)
