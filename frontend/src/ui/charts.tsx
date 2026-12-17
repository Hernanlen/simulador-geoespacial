import { useId, useState } from 'react'
import { LEVEL_COLORS } from '../lib/colors'
import { km2, num, people, signed } from '../lib/format'
import type { History, LevelRow, Part } from '../lib/types'

/** Barras horizontales con el valor al final. Con signo, crecen desde un cero común. */
export function Bars({ items, diverging }: { items: Part[]; diverging?: boolean }) {
  const max = Math.max(...items.map((i) => Math.abs(i.points)), 0.1)
  const negative = diverging && items.some((i) => i.points < 0)
  return (
    <ul className="space-y-1.5">
      {items.map((i) => {
        const width = `${(Math.abs(i.points) / max) * (negative ? 50 : 100)}%`
        const left = negative ? (i.points < 0 ? `calc(50% - ${width})` : '50%') : 0
        return (
          <li key={i.key} className="grid grid-cols-[9.5rem_1fr_2.75rem] items-center gap-2 text-[13px]">
            <span className="truncate" title={i.label}>{i.label}</span>
            <span className="relative h-3.5" aria-hidden>
              {negative && <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line" />}
              <span
                className="absolute inset-y-0 min-w-px"
                style={{
                  left, width, background: diverging ? (i.points > 0 ? 'var(--color-more)' : 'var(--color-less)') : 'var(--color-lv2)',
                  borderRadius: diverging && i.points < 0 ? '4px 0 0 4px' : '0 4px 4px 0',
                }}
              />
            </span>
            <span className="nums text-right font-medium">{diverging ? signed(i.points) : num(i.points, 1)}</span>
          </li>
        )
      })}
    </ul>
  )
}

/** Reparto del territorio por nivel, con la situación base debajo si hay cambios. */
export function LevelBars({ rows, base, labels }: { rows: LevelRow[]; base?: LevelRow[]; labels: string[] }) {
  const bar = (data: LevelRow[], tall: boolean) => {
    const total = data.reduce((s, r) => s + r.km2, 0) || 1
    return (
      <div className={`flex gap-0.5 overflow-hidden rounded ${tall ? 'h-5' : 'h-2'}`} aria-hidden>
        {data.map((r) => r.km2 > 0 && (
          <span key={r.level} title={`${labels[r.level]}: ${km2(r.km2)} km² (${num((r.km2 / total) * 100)} %)`}
            style={{ flexGrow: r.km2, flexBasis: 0, background: LEVEL_COLORS[r.level] }} />
        ))}
      </div>
    )
  }
  return (
    <div>
      {bar(rows, true)}
      {base && <div className="mt-1 flex items-center gap-2"><div className="flex-1">{bar(base, false)}</div><span className="text-xs text-muted">base</span></div>}
      <table className="mt-2.5 w-full text-[13px]">
        <thead className="text-left text-xs text-muted"><tr><th className="font-normal">Nivel</th><th className="text-right font-normal">Área</th><th className="text-right font-normal">Personas</th></tr></thead>
        <tbody>
          {[...rows].reverse().map((r) => (
            <tr key={r.level}>
              <td className="py-0.5"><span className="mr-2 inline-block size-2.5 rounded-sm ring-1 ring-ink/15" style={{ background: LEVEL_COLORS[r.level] }} />{labels[r.level]}</td>
              <td className="nums text-right">{km2(r.km2)} km²</td>
              <td className="nums text-right">{people(r.population)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Serie anual. Al pasar el cursor muestra el valor; al hacer clic elige el año. */
export function YearChart({ history, year, onPick, height = 72, label }: {
  history: History; year: number; onPick?: (y: number) => void; height?: number; label: string
}) {
  const id = useId()
  const [hover, setHover] = useState<number | null>(null)
  const { years, values } = history
  const lo = Math.min(...values), hi = Math.max(...values)
  const pad = Math.max((hi - lo) * 0.18, 0.5)
  const x = (i: number) => ((i + 0.5) / years.length) * 100
  const y = (v: number) => 100 - ((v - lo + pad) / (hi - lo + 2 * pad)) * 100
  const path = values.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join('')
  const shown = hover ?? years.indexOf(year)
  return (
    <div className="relative select-none" style={{ height }} onMouseLeave={() => setHover(null)}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible" role="img" aria-labelledby={id}>
        <title id={id}>{`${label}. ${years[0]}: ${num(values[0], 1)}; ${years.at(-1)}: ${num(values.at(-1)!, 1)}.`}</title>
        <path d={path} fill="none" stroke="var(--color-lv2)" strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      {shown >= 0 && (
        <>
          <span className="pointer-events-none absolute inset-y-0 w-px bg-ink/20" style={{ left: `${x(shown)}%` }} />
          <span className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface"
            style={{ left: `${x(shown)}%`, top: `${y(values[shown])}%`, background: 'var(--color-lv2)' }} />
          <span className="nums pointer-events-none absolute -top-1 whitespace-nowrap rounded bg-ink px-1.5 py-0.5 text-xs text-white"
            style={{ left: `${x(shown)}%`, transform: `translate(${shown < 3 ? '0' : shown > years.length - 4 ? '-100%' : '-50%'}, -100%)` }}>
            {years[shown]}: {num(values[shown], 1)}
          </span>
        </>
      )}
      <div className="absolute inset-0 flex">
        {years.map((yr, i) => (
          <button key={yr} type="button" tabIndex={-1} aria-hidden className="h-full flex-1" disabled={!onPick}
            onMouseEnter={() => setHover(i)} onClick={() => onPick?.(yr)} />
        ))}
      </div>
    </div>
  )
}
