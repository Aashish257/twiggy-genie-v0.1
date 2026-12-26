import type { OrderActions } from '../useOrders.ts'
import { isActive, NO_CONNECTION } from '../words.ts'
import { ReceiptIcon } from './icons.tsx'
import { OrderCard } from './OrderCard.tsx'
import { Button, Notice, Spinner } from './ui.tsx'

export function OrdersPage({ actions }: { actions: OrderActions }) {
  const { orders, failed, total } = actions
  const groups = [
    { title: 'In progress', list: (orders ?? []).filter((order) => isActive(order.status)) },
    { title: 'Past orders', list: (orders ?? []).filter((order) => !isActive(order.status)) },
  ]
  return (
    <div className="space-y-6">
      {failed && (
        <Notice
          action={
            <Button look="secondary" onClick={() => void actions.refresh()}>
              Try again
            </Button>
          }
        >
          {NO_CONNECTION}
          {orders && ' The status below may be out of date.'}
        </Notice>
      )}
      {!orders && !failed && (
        <p role="status" className="flex items-center gap-2 text-muted">
          <Spinner /> Loading your orders
        </p>
      )}
      {orders?.length === 0 && (
        <div className="flex flex-col items-center rounded-2xl border border-line bg-paper px-4 py-12 text-center sm:py-20">
          <ReceiptIcon className="size-16 text-control" strokeWidth="1.700" />
          <p className="mt-4 text-lg font-bold">No orders yet</p>
          <p className="mt-1 text-muted">Once you confirm an order, you can follow it here.</p>
          <a
            href="#/"
            className="mt-4 inline-flex min-h-11 items-center rounded-lg bg-brand px-4 font-semibold text-white hover:bg-brand-strong"
          >
            Find something to eat
          </a>
        </div>
      )}
      {groups.map(
        ({ title, list }) =>
          list.length > 0 && (
            <section key={title}>
              <h2 className="mb-3 text-lg font-bold">{title}</h2>
              <div className="space-y-4">
                {list.map((order) => (
                  <OrderCard key={order.order_id} order={order} actions={actions} />
                ))}
              </div>
            </section>
          ),
      )}
      {orders && orders.length < total && (
        <Button look="secondary" onClick={() => void actions.loadMore()}>
          Show older orders
        </Button>
      )}
    </div>
  )
}
