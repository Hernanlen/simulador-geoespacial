import type { Hazard } from '../lib/types'

const BLUE = '#1a4f9c', RED = '#d3222a', YELLOW = '#f5c400', WHITE = '#ffffff'

/** Banderas del código marítimo. Cada riesgo usa la de su inicial: Delta, Sierra y Charlie. */
const FLAGS: Record<string, { bands?: string[]; columns?: string[]; square?: [string, string]; title: string }> = {
  D: { bands: [YELLOW, BLUE, YELLOW], title: 'Delta' },
  S: { square: [WHITE, BLUE], title: 'Sierra' },
  C: { bands: [BLUE, WHITE, RED, WHITE, BLUE], title: 'Charlie' },
  L: { title: 'Lima' }, A: { title: 'Alfa' }, P: { square: [BLUE, WHITE], title: 'Papa' }, Z: { title: 'Zulú' },
}
export const HAZARD_FLAG: Record<Hazard, string> = { landslide: 'D', drought: 'S', heat: 'C' }

function Pattern({ letter }: { letter: string }) {
  const f = FLAGS[letter]
  if (f.bands) return f.bands.map((c, i) => <rect key={i} y={(i * 30) / f.bands!.length} width="30" height={30 / f.bands!.length + 0.1} fill={c} />)
  if (f.square) return <><rect width="30" height="30" fill={f.square[0]} /><rect x="8.5" y="8.5" width="13" height="13" fill={f.square[1]} /></>
  if (letter === 'L') return <><rect width="30" height="30" fill={YELLOW} /><path d="M15 0h15v15H15zM0 15h15v15H0z" fill="#111d2b" /></>
  if (letter === 'A') return <><path d="M0 0h15v30H0z" fill={WHITE} /><path d="M15 0h15l-7 15 7 15H15z" fill={BLUE} /></>
  return <><path d="M0 0h30L15 15z" fill={YELLOW} /><path d="M30 0v30L15 15z" fill={BLUE} /><path d="M30 30H0l15-15z" fill={RED} /><path d="M0 30V0l15 15z" fill="#111d2b" /></>
}

export function Flag({ letter, size = 20, className }: { letter: string; size?: number; className?: string }) {
  return (
    <svg viewBox="0 0 30 30" width={size} height={size} aria-hidden className={className} style={{ flex: 'none', boxShadow: '0 0 0 1px rgb(16 38 63 / .22)' }}>
      <Pattern letter={letter} />
    </svg>
  )
}
export const HazardFlag = ({ hazard, size, className }: { hazard: Hazard; size?: number; className?: string }) =>
  <Flag letter={HAZARD_FLAG[hazard]} size={size} className={className} />

/** «LA PAZ» izada en banderas. */
export const FlagHoist = ({ size = 18 }: { size?: number }) => (
  <span aria-hidden className="inline-flex items-center gap-[3px]">
    {['L', 'A', '', 'P', 'A', 'Z'].map((l, i) => (l ? <Flag key={i} letter={l} size={size} /> : <i key={i} className="w-1.5" />))}
  </span>
)
