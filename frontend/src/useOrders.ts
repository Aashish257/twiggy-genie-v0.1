import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { ApiError, request, streamOrders } from './api.ts'
import type { Order } from './types.ts'
import { isActive } from './words.ts'

const RETRY_MS = 5000

/** A step that an order took while the user was here */
export interface OrderNews {
  key: string
  order: Order
  status: string
  at: string
  /** How many chat messages came before it */
  after: number
}

/** The steps an order took since it was last seen, or none if it is new here. */
export const stepsSince = (seen: string | undefined, order: Order) => {
  if (seen === undefined || seen === order.status) return []
  return order.history.slice(order.history.findIndex((step) => step.status === seen) + 1)
}

export function useOrders(chatLength: RefObject<number>) {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [total, setTotal] = useState(0)
  const [failed, setFailed] = useState(false)
  const [news, setNews] = useState<OrderNews[]>([])
  const seen = useRef(new Map<string, string>())

  /** Take over what the server says about some orders, newest first. */
  const merge = useCallback(
    (fresh: Order[]) => {
      const steps = fresh.flatMap((order) =>
        stepsSince(seen.current.get(order.order_id), order).map((step) => ({
          ...step,
          key: `${order.order_id} ${step.status}`,
          order,
          after: chatLength.current,
        })),
      )
      for (const order of fresh) seen.current.set(order.order_id, order.status)
      if (steps.length) {
        setNews((old) => [...old, ...steps.filter((step) => old.every((one) => one.key !== step.key))])
      }
      setOrders((old) => {
        const ids = new Set(fresh.map((order) => order.order_id))
        return [...fresh, ...(old ?? []).filter((order) => !ids.has(order.order_id))].sort(
          (a, b) => Date.parse(b.placed_at) - Date.parse(a.placed_at),
        )
      })
    },
    [chatLength],
  )

  /** Returns the newest orders, or null if the server could not be reached. */
  const refresh = useCallback(async (): Promise<Order[] | null> => {
    try {
      const page = await request<{ items: Order[]; total: number }>('GET', '/orders')
      merge(page.items)
      setTotal(page.total)
      setFailed(false)
      return page.items
    } catch {
      setFailed(true)
      return null
    }
  }, [merge])

  const loadMore = async () => {
    try {
      const page = await request<{ items: Order[]; total: number }>(
        'GET',
        `/orders?offset=${orders?.length ?? 0}`,
      )
      merge(page.items)
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }

  /** Returns a message for the user if the order was not cancelled. */
  const cancel = async (orderId: string): Promise<string | null> => {
    try {
      const order = await request<Order>('POST', `/orders/${orderId}/cancel`)
      // The user did this here, so it is no news.
      seen.current.set(orderId, order.status)
      merge([order])
      return null
    } catch (error) {
      const latest = await refresh()
      if (latest?.find((order) => order.order_id === orderId)?.status === 'CANCELLED') return null
      if (error instanceof ApiError && error.reasons.includes('too_late_to_cancel'))
        return 'The restaurant has already gone too far with this order to cancel it.'
      return "We couldn't confirm the cancellation. Check the status here before you try again."
    }
  }

  const active = orders?.some((order) => isActive(order.status)) ?? false
  useEffect(() => {
    if (!active) return
    let stream: AbortController | null = null
    let retry: ReturnType<typeof setTimeout> | undefined

    /** The server pushes each step. If that fails, ask now and then instead, and keep trying. */
    const follow = async () => {
      const current = new AbortController()
      stream = current
      try {
        await streamOrders((changed) => {
          merge(changed)
          setFailed(false)
        }, current.signal)
      } catch {
        // Handled below, like a stream that ended.
      }
      if (current.signal.aborted) return
      // An order may have finished while there was no connection, and then no stream tells.
      await refresh()
      if (!current.signal.aborted) retry = setTimeout(() => void follow(), RETRY_MS)
    }
    const stop = () => {
      clearTimeout(retry)
      stream?.abort()
      stream = null
    }
    // A tab in the background needs no connection. It catches up when the user comes back.
    const onVisibility = () => {
      stop()
      if (!document.hidden) void follow()
    }
    onVisibility()
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      stop()
    }
  }, [active, merge, refresh])

  // Without the list, nobody knows that there is an order to follow. So keep asking for it.
  useEffect(() => {
    if (!failed || active) return
    const retry = setInterval(() => {
      if (!document.hidden) void refresh()
    }, RETRY_MS)
    return () => clearInterval(retry)
  }, [failed, active, refresh])

  return { orders, total, failed, news, refresh, loadMore, cancel }
}

export type OrderActions = ReturnType<typeof useOrders>
