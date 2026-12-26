import { useState } from 'react'
import { request } from '../api.ts'
import type { Profile } from '../types.ts'
import type { Memory } from '../useMemory.ts'
import { count, NO_CONNECTION, orderInWords } from '../words.ts'
import { Button, Notice, QuestionDialog } from './ui.tsx'

interface Props {
  profile: Profile
  memory: Memory
  onProfile: (profile: Profile) => void
}

/** Permission to use past orders, what is remembered because of it, and a way to forget it */
export function OrderMemory({ profile, memory, onProfile }: Props) {
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const enabled = profile.remember_orders

  const attempt = async (work: () => Promise<void>) => {
    setBusy(true)
    setProblem(null)
    try {
      await work()
    } catch {
      setProblem(`${NO_CONNECTION} Nothing was changed.`)
    } finally {
      setBusy(false)
    }
  }
  const change = (remember_orders: boolean) =>
    attempt(async () => onProfile(await request<Profile>('PATCH', '/profile', { remember_orders })))

  return (
    <section aria-labelledby="memory-title">
      <h2 id="memory-title" className="text-xl font-bold">
        Order memory
      </h2>
      <label className="mt-1 flex min-h-11 items-center justify-between gap-4 font-semibold">
        Let Genie use my past orders
        <input
          type="checkbox"
          role="switch"
          checked={enabled}
          disabled={busy}
          aria-describedby="memory-hint"
          onChange={(event) => void change(event.target.checked)}
          className="relative h-7 w-12 shrink-0 cursor-pointer appearance-none rounded-full bg-control transition-colors duration-150 before:absolute before:top-1 before:left-1 before:size-5 before:rounded-full before:bg-white before:transition-transform before:duration-150 checked:bg-brand checked:before:translate-x-5 disabled:cursor-not-allowed disabled:opacity-55 forced-colors:appearance-auto"
        />
      </label>
      <p id="memory-hint" className="max-w-prose text-sm text-muted">
        Then you can say "my usual" in the chat. Genie still checks your diet, allergies and budget,
        and asks before it orders. Your diet and allergies are never changed by this.
        The switch works at once, without saving.
      </p>
      {problem && (
        <div className="mt-3">
          <Notice>{problem}</Notice>
        </div>
      )}
      {enabled && memory.orders?.length === 0 && (
        <p className="mt-4 text-muted">Nothing is remembered yet. Your next order will be.</p>
      )}
      {enabled && !!memory.orders?.length && (
        <>
          <h3 className="mt-4 font-semibold">What Genie remembers</h3>
          <ul className="mt-1 divide-y divide-line">
            {memory.orders.map((order) => (
              <li
                key={order.restaurant_id + order.items.map((item) => item.dish_id).join()}
                className="flex justify-between gap-4 py-2"
              >
                <span>{orderInWords(order)}</span>
                <span className="shrink-0 text-muted">{count(order.times, 'order')}</span>
              </li>
            ))}
          </ul>
          <Button look="secondary" className="mt-3" busy={busy} onClick={() => setAsking(true)}>
            Forget these
          </Button>
        </>
      )}
      {asking && (
        <QuestionDialog
          onClose={() => setAsking(false)}
          question={{
            title: 'Forget your past orders?',
            text: 'Genie will no longer use them. They stay on your orders page.',
            accept: 'Forget them',
            onAccept: () => void attempt(memory.forget),
          }}
        />
      )}
    </section>
  )
}
