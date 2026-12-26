import { useState } from 'react'
import type { Order } from '../types.ts'
import type { OrderActions } from '../useOrders.ts'
import { dishPhoto } from '../photos.ts'
import { clock, dayAndTime, isActive, ORDER_LABELS, ORDER_STAGES, rupees } from '../words.ts'
import { DemoPopover } from './DemoDetails.tsx'
import { DishPicture } from './DishPicture.tsx'
import { CheckIcon, PinIcon } from './icons.tsx'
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

  const [first] = order.items
  const photo = first && dishPhoto(first.name)

  return (
    // Its own width decides the layout, because the same card is in the chat and on the orders page.
    <article
      aria-label={`Order from ${order.restaurant_name}`}
      className="@container rounded-2xl border border-line bg-card"
    >
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 p-4 @2xl:gap-x-6 @2xl:p-6">
        <DishPicture
          name={first?.name ?? ''}
          photo={photo}
          className="size-16 rounded-xl @2xl:row-span-2 @2xl:size-32"
        />
        <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0">
            <p className="text-lg leading-snug font-bold break-words @2xl:text-xl">
              {order.restaurant_name}
            </p>
            <p className="text-sm text-muted">{dayAndTime(order.placed_at)}</p>
          </div>
          <h3
            aria-live="polite"
            className={`rounded-full px-3 py-1 text-sm font-bold ${
              cancelled
                ? 'bg-line text-ink'
                : isActive(order.status)
                  ? 'bg-placed text-white'
                  : 'bg-placed-soft text-placed'
            }`}
          >
            {ORDER_LABELS[order.status] ?? order.status} · simulated
          </h3>
        </header>
        <ul className="col-span-2 space-y-2 @2xl:col-span-1 @2xl:col-start-2">
          {order.items.map((item) => (
            <li key={item.dish_id} className="flex justify-between gap-4">
              <span className="min-w-0">
                {item.quantity} × {item.name}
                {item.quantity > 1 && (
                  <span className="block text-sm text-muted tabular-nums">
                    {rupees(item.unit_price)} each
                  </span>
                )}
              </span>
              <span className="tabular-nums">{rupees(item.line_total)}</span>
            </li>
          ))}
          <li className="flex items-baseline justify-between gap-4 border-t border-line pt-2 font-bold">
            <span>Total</span>
            <span className="text-xl tabular-nums">{rupees(order.total)}</span>
          </li>
        </ul>
      </div>

      <div className="mx-4 border-y border-line py-4 @2xl:mx-6 @2xl:py-6">
        <Timeline order={order} />
      </div>

      <footer className="space-y-3 p-4 @2xl:px-6">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
          <p className="flex min-w-0 gap-2">
            <PinIcon className="mt-0.5 size-5 shrink-0 text-brand" />
            <span className="min-w-0 break-words">
              {cancelled ? 'Was going to' : 'Delivery to'}{' '}
              {[order.delivery_address, order.delivery_city].filter(Boolean).join(', ')}
            </span>
          </p>
          {order.can_cancel && (
            <Button look="secondary" busy={cancelling} onClick={() => setAsking(true)}>
              Cancel order
            </Button>
          )}
        </div>
        {problem && <Notice>{problem}</Notice>}
        <div className="text-sm text-muted">
          Simulated order. No food is delivered and nothing is paid.{photo && ' The photo is an example.'}{' '}
          <DemoPopover className="-my-3 inline-flex min-h-11 items-center text-brand-strong underline underline-offset-4 hover:text-ink">
            Privacy & demo details
          </DemoPopover>
        </div>
      </footer>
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

/** Downwards on a narrow card, sideways on a wide one */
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
    <ol aria-label="Order progress" className="@2xl:flex">
      {stages.map((stage, index) => {
        const at = times.get(stage.status)
        const now = stage.status === order.status
        const last = index === stages.length - 1
        return (
          <li
            key={stage.status}
            aria-current={now ? 'step' : undefined}
            className="relative flex gap-3 pb-3 last:pb-0 @2xl:flex-1 @2xl:flex-col @2xl:items-center @2xl:gap-0 @2xl:pb-0 @2xl:text-center"
          >
            {!last && (
              <span
                aria-hidden="true"
                className={`absolute top-5 bottom-0 left-[9px] w-0.5 @2xl:top-[13px] @2xl:bottom-auto @2xl:left-1/2 @2xl:h-0.5 @2xl:w-full ${times.has(stages[index + 1].status) ? 'bg-placed' : 'bg-line'}`}
              />
            )}
            <span
              aria-hidden="true"
              className={`relative mt-0.5 grid size-5 shrink-0 place-items-center rounded-full @2xl:mt-0 @2xl:mb-2 @2xl:size-7 ${
                !at
                  ? 'border-2 border-line bg-card'
                  : stage.status === 'CANCELLED'
                    ? 'bg-muted text-white'
                    : 'bg-placed text-white'
              }`}
            >
              {at && <CheckIcon className="size-3.5 @2xl:size-4" strokeWidth="3" />}
            </span>
            <span className={now ? 'font-bold' : at ? '' : 'text-muted'}>
              {stage.label}
              {!at && <span className="sr-only"> (not yet)</span>}
            </span>
            {at && <time className="mt-0.5 ml-auto text-sm text-muted tabular-nums @2xl:mt-0 @2xl:ml-0">{clock(at)}</time>}
          </li>
        )
      })}
    </ol>
  )
}
