import { X } from 'lucide-react'
import { type ButtonHTMLAttributes, type CSSProperties, type ReactNode, useEffect, useRef } from 'react'

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'solid' | 'line' | 'ghost' | 'buoy'; active?: boolean }
export function Button({ tone = 'line', active, className, ...p }: ButtonProps) {
  return (
    <button
      type="button"
      {...p}
      aria-pressed={active}
      className={cx(
        'inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-md px-2.5 text-[13px] font-medium transition-colors disabled:opacity-45',
        tone === 'solid' && 'bg-accent text-white hover:bg-[#114d7b]',
        tone === 'line' && (active ? 'bg-accent-soft text-accent ring-1 ring-accent/50' : 'bg-surface ring-1 ring-line hover:bg-plane'),
        tone === 'buoy' && 'bg-buoy font-semibold text-deep hover:bg-[#ffd633]',
        tone === 'ghost' && (active ? 'bg-accent-soft text-accent' : 'text-muted hover:bg-plane hover:text-ink'),
        className,
      )}
    />
  )
}

export function Segmented<T extends string>({ label, value, options, onChange, className }: {
  label: string; value: T; options: { value: T; label: string; disabled?: boolean; title?: string }[]; onChange: (v: T) => void; className?: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cx('flex rounded-md bg-plane p-0.5', className)}>
      {options.map((o) => (
        <button
          key={o.value} type="button" role="radio" aria-checked={o.value === value} disabled={o.disabled} title={o.title}
          onClick={() => onChange(o.value)}
          className={cx(
            'h-7 flex-1 whitespace-nowrap rounded px-2.5 text-[13px] font-medium transition-colors disabled:opacity-40',
            o.value === value ? 'bg-surface text-ink shadow-[0_0_0_1px_rgb(16_38_63/.12)]' : 'text-muted hover:text-ink',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Slider({ label, value, min, max, step = 1, neutral = min, text, hint, onChange }: {
  label: string; value: number; min: number; max: number; step?: number; neutral?: number; text: string; hint?: string
  onChange: (v: number) => void
}) {
  const pct = (v: number) => ((v - min) / (max - min)) * 100
  const [a, b] = [Math.min(pct(neutral), pct(value)), Math.max(pct(neutral), pct(value))]
  return (
    <label className="block">
      <span className="flex items-baseline justify-between gap-2">
        <span className="font-medium">{label}</span>
        <span className={cx('nums text-[13px]', value === neutral ? 'text-muted' : 'font-semibold text-accent')}>{text}</span>
      </span>
      <input
        type="range" className="slider" min={min} max={max} step={step} value={value} aria-label={label} aria-valuetext={text}
        style={{ '--a': `${a}%`, '--b': `${b}%` } as CSSProperties}
        onChange={(e) => onChange(Number(e.target.value))}
        onDoubleClick={() => onChange(neutral)}
      />
      {hint && <span className="-mt-0.5 block text-xs text-muted">{hint}</span>}
    </label>
  )
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-t border-line px-4 py-3.5 first:border-t-0">
      <div className="mb-2 flex min-h-6 items-center justify-between gap-2">
        <h2 className="font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose() }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className={cx('m-auto max-h-[86dvh] w-[calc(100vw-2rem)] overflow-hidden rounded-xl bg-surface p-0 text-ink backdrop:bg-ink/45', wide ? 'max-w-3xl' : 'max-w-md')}
    >
      <div className="flex max-h-[86dvh] flex-col">
        <header className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-base font-semibold">{title}</h2>
          <Button tone="ghost" className="w-8 px-0" aria-label="Cerrar" onClick={onClose}><X size={17} /></Button>
        </header>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </dialog>
  )
}

export const inputClass = 'h-9 w-full rounded-md bg-surface px-2.5 ring-1 ring-line placeholder:text-muted/80 focus:outline-2 focus:outline-accent'

export function Note({ tone = 'info', children }: { tone?: 'info' | 'warn' | 'error'; children: ReactNode }) {
  return (
    <p role={tone === 'error' ? 'alert' : undefined}
      className={cx('rounded-md px-3 py-2 text-[13px]', tone === 'info' && 'bg-plane text-muted', tone === 'warn' && 'bg-[#fff3d6] text-[#5f4300]', tone === 'error' && 'bg-[#fdeaea] text-[#8c1f20]')}>
      {children}
    </p>
  )
}

export { cx }
