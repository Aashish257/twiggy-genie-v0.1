import { useState } from 'react'
import type { Order } from '../types.ts'
import type { OrderActions } from '../useOrders.ts'
import { clock, dayAndTime, ORDER_HEADLINES, ORDER_STAGES, rupees } from '../words.ts'
import { CheckIcon } from './icons.tsx'
import { Button, Notice, QuestionDialog } from './ui.tsx'

/** A placed order, with the status that the backend reports */
export function OrderCard({ order: given, actions }: { order: Order; actions: OrderActions }) {
  const [asking, setAsking] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  // The copy inside an old chat reply is outdated as soon as the kitchen moves on.
  const order = actions.orders?.find((one) => one.order_id === given.order_id) ?? given
  const cancelled = order.status === 'CANCELLED'

  const cancel = async () => {
    setCancelling(true)
    setProblem(await actions.cancel(order.order_id))
    setCancelling(false)
  }

  return (
    <article
      aria-label={`Order from ${order.restaurant_name}`}
      className="overflow-hidden rounded-2xl border border-line bg-card"
    >
      <header className={`px-4 py-3 ${cancelled ? 'bg-page' : 'bg-placed-soft text-placed'}`}>
        <h3 className="flex items-center gap-2 text-lg font-bold" aria-live="polite">
          {!cancelled && <CheckIcon className="shrink-0" />}
          {ORDER_HEADLINES[order.status] ?? order.status}
        </h3>
        <p className="text-sm">
          {order.restaurant_name}, {dayAndTime(order.placed_at)}
        </p>
      </header>
      <div className="p-4">
        <div className="grid gap-4 md:grid-cols-2 md:gap-8">
          <Timeline order={order} />
          <ul className="space-y-1 border-t border-line pt-3 md:border-0 md:pt-0">
            {order.items.map((item) => (
              <li key={item.dish_id} className="flex justify-between gap-3">
                <span>
                  {item.quantity} × {item.name}
                </span>
                <span className="tabular-nums">{rupees(item.line_total)}</span>
              </li>
            ))}
            <li className="flex justify-between gap-3 pt-1 font-bold">
              <span>Total</span>
              <span className="tabular-nums">{rupees(order.total)}</span>
            </li>
          </ul>
        </div>
        <p className="mt-3 text-sm text-muted">Simulated order. No food is delivered and nothing is paid.</p>
        <p className="mt-2 text-sm break-words text-muted">
          {cancelled ? 'Was going to' : 'Delivery to'}{' '}
          {[order.delivery_address, order.delivery_city].filter(Boolean).join(', ')}
        </p>
        {problem && (
          <div className="mt-3">
            <Notice>{problem}</Notice>
          </div>
        )}
        {order.can_cancel && (
          <Button
            look="secondary"
            className="mt-4"
            busy={cancelling}
            onClick={() => setAsking(true)}
          >
            Cancel order
          </Button>
        )}
      </div>
      {asking && (
        <QuestionDialog
          onClose={() => setAsking(false)}
          question={{
            title: 'Cancel this order?',
            text: `Your ${rupees(order.total)} order from ${order.restaurant_name} will not be delivered.`,
            accept: 'Cancel order',
            onAccept: () => void cancel(),
          }}
        />
      )}
    </article>
  )
}

function Timeline({ order }: { order: Order }) {
  const times = new Map(order.history.map((entry) => [entry.status, entry.at]))
  const stages =
    order.status === 'CANCELLED'
      ? [
          ...ORDER_STAGES.filter((stage) => times.has(stage.status)),
          { status: 'CANCELLED', label: 'Cancelled' },
        ]
      : ORDER_STAGES
  return (
    <ol aria-label="Order progress">
      {stages.map((stage, index) => {
        const at = times.get(stage.status)
        const now = stage.status === order.status
        const last = index === stages.length - 1
        return (
          <li
            key={stage.status}
            aria-current={now ? 'step' : undefined}
            className="relative flex gap-3 pb-3 last:pb-0"
          >
            {!last && (
              <span
                aria-hidden="true"
                className={`absolute top-5 bottom-0 left-[9px] w-0.5 ${times.has(stages[index + 1].status) ? 'bg-placed' : 'bg-line'}`}
              />
            )}
            <span
              aria-hidden="true"
              className={`relative mt-0.5 grid size-5 shrink-0 place-items-center rounded-full ${
                !at
                  ? 'border-2 border-line bg-card'
                  : stage.status === 'CANCELLED'
                    ? 'bg-muted text-white'
                    : 'bg-placed text-white'
              }`}
            >
              {at && <CheckIcon className="size-3.5" strokeWidth="3" />}
            </span>
            <span className={now ? 'font-bold' : at ? '' : 'text-muted'}>
              {stage.label}
              {!at && <span className="sr-only"> (not yet)</span>}
            </span>
            {at && <time className="ml-auto text-sm text-muted tabular-nums">{clock(at)}</time>}
          </li>
        )
      })}
    </ol>
  )
}
