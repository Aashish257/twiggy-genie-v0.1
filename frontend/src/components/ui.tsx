import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { CartQuestion } from '../useCart.ts'
import type { Dish } from '../types.ts'
import { VEG_LABEL } from '../words.ts'
import { AlertIcon } from './icons.tsx'

const LOOKS = {
  primary: 'bg-brand text-white hover:bg-brand-strong',
  secondary: 'border border-control bg-card text-ink hover:bg-page',
  quiet: 'text-brand-strong underline underline-offset-4 hover:text-ink',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof LOOKS
  busy?: boolean
}

export function Button({ look = 'primary', busy, className = '', children, ...props }: ButtonProps) {
  return (
    <button
      type="button"
      {...props}
      disabled={props.disabled || busy}
      aria-busy={busy}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 font-semibold transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-55 ${LOOKS[look]} ${className}`}
    >
      {busy && <Spinner />}
      {children}
    </button>
  )
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="size-4 shrink-0 animate-spin rounded-full border-2 border-current border-t-transparent"
    />
  )
}

export function Notice({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div role="alert" className="rounded-lg bg-caution-soft p-3 text-caution">
      <div className="flex gap-2">
        <AlertIcon className="mt-0.5 size-5 shrink-0" />
        <div className="min-w-0">{children}</div>
      </div>
      {action && <div className="mt-2 flex flex-wrap gap-2 pl-7">{action}</div>}
    </div>
  )
}

/** This is a demonstration. Nobody may take it for a real shop, or type in who they really are. */
export function DemoNotice({ className = '' }: { className?: string }) {
  return (
    <section aria-label="About this demo" className={`text-sm text-caution ${className}`}>
      <strong>Demo, orders are simulated.</strong> No food is delivered and nothing is paid. Do not enter
      real personal details.
    </section>
  )
}

/** The square mark on Indian food packaging. Shape differs too, so colour is not needed. */
export function VegMark({ type }: { type: Dish['veg_type'] }) {
  const color = { veg: 'text-[#17803d]', egg: 'text-[#a35c00]', nonveg: 'text-[#9b2c1c]' }[type]
  return (
    <svg
      role="img"
      aria-label={VEG_LABEL[type]}
      viewBox="0 0 16 16"
      className={`size-4 shrink-0 ${color}`}
    >
      <rect x="1" y="1" width="14" height="14" rx="2" fill="none" stroke="currentColor" strokeWidth="1.700" />
      {type === 'nonveg' ? (
        <path d="m8 4 4.500 7.500h-9z" fill="currentColor" />
      ) : (
        <circle cx="8" cy="8" r="3.500" fill={type === 'veg' ? 'currentColor' : 'none'} stroke="currentColor" />
      )}
    </svg>
  )
}

/** A question that must be answered first. The browser keeps the focus inside. */
export function QuestionDialog({ question, onClose }: { question: CartQuestion; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={onClose}
      aria-labelledby="question-title"
      aria-describedby="question-text"
      className="m-auto w-[min(26rem,calc(100vw-2rem))] rounded-2xl bg-card p-5 text-ink"
    >
      <h2 id="question-title" className="text-xl font-bold">
        {question.title}
      </h2>
      <p id="question-text" className="mt-2">
        {question.text}
      </p>
      <div className="mt-5 flex flex-wrap justify-end gap-3">
        <Button look="secondary" onClick={onClose}>
          Go back
        </Button>
        <Button
          onClick={() => {
            onClose()
            question.onAccept()
          }}
        >
          {question.accept}
        </Button>
      </div>
    </dialog>
  )
}
