import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query'
import type { FeatureCollection } from 'geojson'
import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { api, payload, simulate, unpack } from './api'
import { relevantLevers, useApp } from './store'
import type { Area, CellDetail, Meta, Notification, Packed, SavedScenario, Scenario, SituationBoard, User, Zone, ZoneRow } from './types'

const FOREVER = { staleTime: Infinity, gcTime: Infinity }

export const useMeta = () => useQuery({ queryKey: ['meta'], queryFn: () => api<Meta>('/meta'), ...FOREVER })
export const useZones = (year: number) => useQuery({
  queryKey: ['zones', year], queryFn: () => api<ZoneRow[]>(`/zones?year=${year}`), placeholderData: keepPreviousData, ...FOREVER,
})
export const useSituations = (year: number, zone: Zone | null, on = true) => {
  const body = { year, zone: payload({ hazard: 'landslide', year, levers: {}, zone }).zone }
  return useQuery({ queryKey: ['situations', body], queryFn: () => api<SituationBoard>('/situations', body), enabled: on, placeholderData: keepPreviousData, ...FOREVER })
}

export const MetaContext = createContext<Meta>(null!)
export const useMetaData = () => useContext(MetaContext)

export const useSimulation = (s: Scenario | null) => useQuery({
  queryKey: ['sim', s && payload(s)], queryFn: () => simulate(s!),
  // Cada resultado ocupa unos 9 MB: se guardan poco tiempo y sin comparar valor por valor con el anterior.
  enabled: !!s, placeholderData: keepPreviousData, staleTime: Infinity, gcTime: 60_000, structuralSharing: false,
})

export const useCell = (cell: number | null, s: Scenario) => useQuery({
  queryKey: ['cell', cell, payload(s)], queryFn: () => api<CellDetail>(`/cells/${cell}`, payload(s)),
  enabled: cell !== null, placeholderData: keepPreviousData, staleTime: Infinity,
})

/** Escenario actual, con una pausa corta para no pedir un cálculo por cada píxel del deslizador. */
export function useCurrentScenario(): Scenario {
  const meta = useMetaData()
  const { hazard, year, levers, zone } = useApp()
  const now = useMemo<Scenario>(() => ({ hazard, year, levers: relevantLevers(levers, hazard, meta), zone }), [hazard, year, levers, zone, meta])
  const [settled, setSettled] = useState(now)
  useEffect(() => {
    const t = setTimeout(() => setSettled(now), 130)
    return () => clearTimeout(t)
  }, [now])
  return settled
}

/** Escenario A: mismo riesgo y zona que el actual, con su propio año y cambios. */
export function useReferenceScenario(current: Scenario): Scenario | null {
  const meta = useMetaData()
  const { compare, reference } = useApp()
  return useMemo(() => compare === 'off' ? null : {
    hazard: current.hazard, zone: current.zone, year: reference?.year ?? current.year,
    levers: reference ? relevantLevers(reference.levers, current.hazard, meta) : {},
  }, [compare, reference, current, meta])
}

export function useLayerValues(keys: string[], year: number) {
  const meta = useMetaData()
  return useQueries({
    queries: keys.map((k) => {
      const y = meta.layers[k].yearly ? year : null
      return {
        queryKey: ['layer', k, y], queryFn: async () => unpack((await api<{ values: Packed }>(`/layers/${k}${y ? `?year=${y}` : ''}`)).values), ...FOREVER,
      }
    }),
  })
}

export function useOverlays(keys: string[]) {
  return useQueries({ queries: keys.map((k) => ({ queryKey: ['overlay', k], queryFn: () => api<FeatureCollection>(`/overlays/${k}`), ...FOREVER })) })
}

export const useUser = () => useQuery({ queryKey: ['me'], queryFn: () => api<User | null>('/auth/me'), staleTime: 60_000 })
export const useSaved = (on: boolean) => useQuery({ queryKey: ['scenarios'], queryFn: () => api<SavedScenario[]>('/scenarios'), enabled: on })
export const useAreas = (on: boolean) => useQuery({ queryKey: ['areas'], queryFn: () => api<Area[]>('/areas'), enabled: on })
export const useNotifications = (on: boolean) => useQuery({
  queryKey: ['notifications'], queryFn: () => api<Notification[]>('/notifications'), enabled: on, refetchInterval: 5 * 60_000,
})
