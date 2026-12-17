import { type SVGProps, useEffect, useRef } from 'react'

export type Mood = 'idle' | 'talking' | 'thinking' | 'happy'

const WOOL: [number, number, number][] = [
  [100, 138, 46], [62, 128, 24], [56, 152, 22], [78, 172, 22], [104, 176, 22], [128, 170, 22], [145, 150, 22], [139, 127, 24], [100, 112, 30],
]
const TUFT: [number, number, number][] = [[80, 64, 12], [92, 57, 13], [107, 57, 13], [120, 64, 12]]

/** Ovejita guía. Los ojos siguen al puntero; el resto de la animación vive en `index.css`. */
export function Lana({ mood = 'idle', hat = true, ...p }: { mood?: Mood; hat?: boolean } & SVGProps<SVGSVGElement>) {
  const ref = useRef<SVGSVGElement>(null)
  useEffect(() => {
    if (!matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference)').matches) return
    let frame = 0
    const look = (e: PointerEvent) => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const el = ref.current
        if (!el) return
        const b = el.getBoundingClientRect()
        const dx = e.clientX - (b.left + b.width / 2), dy = e.clientY - (b.top + b.height * 0.45), d = Math.hypot(dx, dy) || 1
        const pull = Math.min(d / 120, 1)
        el.style.setProperty('--ex', ((dx / d) * pull).toFixed(2))
        el.style.setProperty('--ey', ((dy / d) * pull).toFixed(2))
      })
    }
    addEventListener('pointermove', look, { passive: true })
    return () => { cancelAnimationFrame(frame); removeEventListener('pointermove', look) }
  }, [])
  const face = '#2b3647'
  return (
    <svg ref={ref} viewBox="20 10 160 190" data-mood={mood} aria-hidden {...p} className={`lana ${p.className ?? ''}`}>
      <g className="all">
        <path d="M80 178v14M120 178v14" stroke={face} strokeWidth="11" strokeLinecap="round" />
        <g className="wool">
          {WOOL.map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r + 2.5} fill="#b9c8d1" />)}
          {WOOL.map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r} fill="#fbf8f1" />)}
          <path d="M66 146q7 7 14 0M118 150q7 7 14 0M92 164q7 7 14 0" fill="none" stroke="#dcdcd2" strokeWidth="2.6" strokeLinecap="round" />
        </g>
        <path d="M76 121q24 15 48 0l3 8q-27 16-54 0z" fill="#d3222a" /><path d="M96 130l-9 17 12-3 8-13z" fill="#b3141c" />
        <g className="head">
          <g className="ear-l"><path d="M73 80C58 72 42 78 40 89c9 8 24 6 34 0z" fill={face} /><path d="M67 82c-8-3-16-1-20 4 6 3 14 2 20-1z" fill="#c98b87" /></g>
          <g className="ear-r"><path d="M127 80c15-8 31-2 33 9-9 8-24 6-34 0z" fill={face} /><path d="M133 82c8-3 16-1 20 4-6 3-14 2-20-1z" fill="#c98b87" /></g>
          <path d="M100 58c20 0 30 13 29 31-1 20-12 38-29 38S72 109 71 89c-1-18 9-31 29-31z" fill={face} />
          <g>
            <ellipse cx="87" cy="86" rx="8.6" ry="9.6" fill="#fff" /><ellipse cx="113" cy="86" rx="8.6" ry="9.6" fill="#fff" />
            <g className="pupil">
              <circle cx="88" cy="87" r="4.9" fill="#0b1c30" /><circle cx="112" cy="87" r="4.9" fill="#0b1c30" />
              <circle cx="89.8" cy="85" r="1.7" fill="#fff" /><circle cx="113.8" cy="85" r="1.7" fill="#fff" />
            </g>
            <ellipse className="lid" cx="87" cy="86" rx="9.2" ry="10.2" fill={face} /><ellipse className="lid" cx="113" cy="86" rx="9.2" ry="10.2" fill={face} />
          </g>
          <g className="jaw">
            <ellipse cx="100" cy="109" rx="15.5" ry="12" fill="#45536a" />
            <path d="M94 104.5l2.6 2.4M106 104.5l-2.6 2.4" stroke="#1a2432" strokeWidth="2.4" strokeLinecap="round" />
            <path className="mouth" d="M93 112q7 6.5 14 0q-7 2.4-14 0z" fill="#f0a7a0" stroke="#1a2432" strokeWidth="1.6" strokeLinejoin="round" />
          </g>
          {TUFT.map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r + 2} fill="#b9c8d1" />)}
          {TUFT.map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r} fill="#fbf8f1" />)}
          {hat && (
            <g transform="rotate(-7 100 50)">
              <path d="M70 37c-4-13 12-20 31-20s34 7 30 20l-5 11H75z" fill="#fff" stroke="#b9c8d1" strokeWidth="1.6" />
              <path d="M74 45h53v10H74z" fill="#10263f" /><path d="M74 53.500q26 6 53 0l5 6q-31 10-62 0z" fill="#0b1c30" />
              <path d="M100.500 29v13M95 33h11M93 37.500q1 6 7.500 6t7.500-6" fill="none" stroke="#d9a400" strokeWidth="2.5" strokeLinecap="round" />
              <circle cx="100.500" cy="27" r="2.500" fill="none" stroke="#d9a400" strokeWidth="2" />
            </g>
          )}
        </g>
        <g fill="#8fb3c6"><circle className="thought" cx="146" cy="58" r="3.500" /><circle className="thought" cx="156" cy="46" r="5" /><circle className="thought" cx="169" cy="32" r="7" /></g>
      </g>
    </svg>
  )
}
