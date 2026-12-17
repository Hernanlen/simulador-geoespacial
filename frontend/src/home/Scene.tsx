import { useMemo } from 'react'
import { Lana } from '../ui/Lana'

/** Onda repetida cada 400 unidades, para que el desplazamiento de la animación no tenga salto. */
const wave = (y: number, h: number) => `M-400 ${y}${Array.from({ length: 12 }, () => `q50 ${-h} 100 0t100 0`).join('')}V960H-400z`

/** Casas de ladrillo escalonadas en la ladera. Siempre las mismas: la posición sale de una fórmula. */
function useHouses() {
  return useMemo(() => Array.from({ length: 96 }, (_, i) => {
    const row = Math.floor(i / 16), k = i % 16
    const rnd = Math.abs(Math.sin(i * 127.1) * 43758.5453) % 1, rnd2 = Math.abs(Math.sin(i * 311.7) * 12543.1) % 1
    const x = 1128 + row * 16 + k * 31 + rnd * 10, y = 668 - row * 21 - k * 6.2 - rnd2 * 7
    return { x, y, w: 17 + rnd * 11, h: 13 + rnd2 * 10, c: ['#b7613f', '#a65133', '#c4754f', '#8f4630', '#cf8a63'][i % 5], lit: rnd > 0.45 }
  }).filter((h) => h.x < 1640).sort((a, b) => a.y - b.y), [])
}

/** El lago, la cordillera y la ciudad en la ladera. Solo decorativo. */
export function Scene({ onLana }: { onLana: () => void }) {
  const houses = useHouses()
  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" className="absolute inset-x-0 bottom-0 h-[50%] w-full sm:h-full" aria-hidden>
      <defs>
        <linearGradient id="water" x2="0" y2="1"><stop offset="0" stopColor="#4f9ab8" /><stop offset="1" stopColor="#17507a" /></linearGradient>
        <linearGradient id="far" x2="0" y2="1"><stop offset="0" stopColor="#86aabd" /><stop offset="1" stopColor="#b9d3dc" /></linearGradient>
      </defs>
      <g fill="#fff" opacity=".8">
        <path className="cloud" d="M980 196c8-22 44-24 54-4 18-10 42 2 40 18h-118c-2-10 10-18 24-14z" opacity=".75" />
        <path className="cloud" d="M1330 130c6-16 32-18 40-3 13-8 31 1 30 13h-87c-2-7 7-13 17-10z" opacity=".6" style={{ animationDuration: '170s' }} />
      </g>

      {/* Cordillera lejana */}
      <path d="M0 640l70-62 52 30 92-88 60 46 74-60 88 72 70-40 92 70 80-46 70 44 110-52 92 48 96-30 130 50 120-58 150 64 108-42 138 60v60H0z" fill="url(#far)" />
      {/* Illimani: tres cumbres nevadas */}
      <g transform="translate(150 0)">
        <path d="M560 660l96-92 60-70 46-34 34 22 40-74 52-62 40 36 34 50 36-18 40 46 52 60 70 74 66 62z" fill="#5f8399" />
        <path d="M716 498l46-34 34 22 40-74 52-62 40 36 34 50 36-18 40 46 24 28-40-6-26 22-30-34-34 30-34-42-30 46-40-18-32 34-30-18-30 20z" fill="#f7fbfc" />
        <path d="M888 350l40 36 34 50 36-18 40 46 24 28-40-6-26 22-30-34-34 30-34-42z" fill="#cbdfe8" />
        <path d="M762 464l34 22 40-74 4 60-28 34-22-16-20 20z" fill="#dfebf0" />
        <path d="M560 660l96-92 60-70 12 20-40 60 18 26-52 56zM838 520l28 52-24 88h-60zM968 520l44 60 10 80h-78z" fill="#4b6f86" opacity=".7" />
      </g>
      {/* Altiplano */}
      <path d="M0 668q180-40 360-16t360-12 380 8 500-26v90H0z" fill="#a8a06c" /><path d="M0 686q220-26 440-8t430-8 360 10 370-18v70H0z" fill="#8c8a58" />

      {/* Ladera con casas y teleférico */}
      <path d="M1010 720q90-50 170-58 110-70 220-104 110-38 200-62v260H1010z" fill="#9a6b4c" /><path d="M1090 720q120-58 240-78 140-60 270-78v180H1090z" fill="#855a41" />
      {houses.map((h, i) => (
        <g key={i}><rect x={h.x} y={h.y} width={h.w} height={h.h} fill={h.c} /><path d={`M${h.x - 1} ${h.y}h${h.w + 2}v-2.500h-${h.w + 2}z`} fill="#d9dee0" opacity=".75" />
          <rect x={h.x + 4} y={h.y + 4.5} width="4" height="4.500" fill={h.lit ? '#ffe9a8' : '#47302a'} /></g>
      ))}
      <path d="M1120 606L1600 372" stroke="#203a50" strokeWidth="2" /><path d="M1330 503v54M1500 420v62" stroke="#4d6577" strokeWidth="5" />
      {[[1160, 586, 220], [1390, 474, 190]].map(([x, y, d]) => (
        <g key={x} className="cabin" style={{ '--to-x': `${d}px`, '--to-y': `${-d * 0.4875}px` } as React.CSSProperties}>
          <path d={`M${x} ${y}v9`} stroke="#203a50" strokeWidth="2" /><rect x={x - 10} y={y + 9} width="20" height="17" rx="4" fill="#d3222a" /><rect x={x - 7} y={y + 12} width="14" height="6.500" rx="1.500" fill="#e4f1f6" />
        </g>
      ))}

      {/* Lago */}
      <rect y="712" width="1600" height="190" fill="url(#water)" />
      <path d="M690 722h230l-26 5 60 7h-320l70-6z" fill="#f2f9fb" opacity=".28" />
      <path className="wave-c" d={wave(738, 7)} fill="#3f8caf" opacity=".75" />

      {/* Muelle con boyas */}
      <g fill="#6d4c36"><path d="M1216 742h384v13h-384z" fill="#b58a62" /><path d="M1232 755h10v46h-10zM1330 755h10v46h-10zM1430 755h10v46h-10zM1530 755h10v46h-10z" /></g>
      <g transform="translate(120 0)"><g className="drift">
        <g className="boat">
          {/* Velas */}
          <path d="M792 452v322" stroke="#e9eef0" strokeWidth="7" strokeLinecap="round" />
          <g className="sail">
            <path d="M801 462q92 138 108 268H801z" fill="#fff" /><path d="M801 462q92 138 108 268h-22q-16-128-86-236z" fill="#e3edf1" />
            <path d="M801 616h78M801 672h94" stroke="#cfdde4" strokeWidth="2" />
            <text x="812" y="653" fontSize="25" fontWeight="800" fill="#10263f" style={{ fontStretch: '88%' }}>BOL</text><text x="812" y="704" fontSize="30" fontWeight="800" fill="#d3222a" style={{ fontStretch: '88%' }}>3812</text>
          </g>
          <path d="M783 480q-66 128-94 246h94z" fill="#f5c400" /><path d="M783 480q-66 128-94 246h24q20-112 70-206z" fill="#dcae00" />
          <path d="M792 452l34 8-34 9z" fill="#d3222a" />
          <g className="cursor-pointer" onClick={onLana}>
            <g transform="translate(884 648)"><Lana width="106" height="126" mood="idle" /></g>
            <g className="max-sm:hidden"><path d="M996 606h196q16 0 16 16v28q0 16-16 16h-184q-4 12-22 16 8-10 8-20-14-2-14-14v-26q0-16 16-16z" fill="#fff" />
              <text x="1001" y="643" fontSize="18.500" fontWeight="600" fill="#10263f">¿Te ayudo? Soy Lana</text></g>
          </g>
          {/* Casco */}
          <path d="M662 762h340q-18 60-62 66H724q-42-8-62-66z" fill="#fff" /><path d="M668 780h328l-6 13H674z" fill="#10263f" /><path d="M690 810q12 14 34 18h216q24-4 38-18z" fill="#d3222a" />
          <path d="M658 756h348v9H658z" fill="#c18d57" />
          <circle cx="964" cy="770" r="15" fill="none" stroke="#f1f5f6" strokeWidth="8" /><circle cx="964" cy="770" r="15" fill="none" stroke="#d3222a" strokeWidth="8" strokeDasharray="11.800 11.800" />
        </g>
      </g></g>
      <path className="wave-b" d={wave(808, 10)} fill="#2a7299" opacity=".88" />
      <g className="boat" style={{ animationDelay: '-2s' }} transform="translate(-560 0)"><path d="M1112 806l11-44h12l11 44z" fill="#d3222a" /><path d="M1118.500 784h21l4 13h-29z" fill="#fff" /><circle cx="1129" cy="757" r="6" fill="#f5c400" /></g>
      <path className="wave-a" d={wave(846, 12)} fill="#17507a" />
    </svg>
  )
}
