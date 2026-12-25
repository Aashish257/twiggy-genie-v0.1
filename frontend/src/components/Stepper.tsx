import type { Dish } from '../types.ts'
import { MinusIcon, PlusIcon, TrashIcon } from './icons.tsx'

interface Props {
  dish: Dish
  quantity: number
  busy: boolean
  disabled: boolean
  onChange: (quantity: number) => void
}

const BUTTON =
  'grid size-11 place-items-center rounded-lg text-brand-strong hover:bg-brand-soft disabled:cursor-not-allowed disabled:opacity-50'

export function Stepper({ dish, quantity, busy, disabled, onChange }: Props) {
  return (
    <div
      role="group"
      aria-label={`Quantity of ${dish.name}`}
      aria-busy={busy}
      className="inline-flex shrink-0 items-center rounded-lg border border-control bg-card"
    >
      <button
        type="button"
        className={BUTTON}
        disabled={disabled}
        aria-label={quantity === 1 ? `Remove ${dish.name}` : `One less ${dish.name}`}
        onClick={() => onChange(quantity - 1)}
      >
        {quantity === 1 ? <TrashIcon className="size-4" /> : <MinusIcon className="size-4" />}
      </button>
      <span className="min-w-6 text-center font-semibold tabular-nums" aria-live="polite">
        {quantity}
      </span>
      <button
        type="button"
        className={BUTTON}
        disabled={disabled || quantity >= 50}
        aria-label={`One more ${dish.name}`}
        onClick={() => onChange(quantity + 1)}
      >
        <PlusIcon className="size-4" />
      </button>
    </div>
  )
}
