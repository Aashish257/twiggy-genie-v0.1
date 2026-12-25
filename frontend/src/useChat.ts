import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, request, streamChat } from './api.ts'
import type { ChatReply, ChatRequest, ChatState, Order } from './types.ts'

export interface Step {
  tool: string
  ok: boolean | null
}

export interface Exchange {
  request_id: string
  message: string
  reply: ChatReply
}

/** The message that has no answer yet */
export interface Current {
  request: ChatRequest
  steps: Step[]
  draft: string
  /**
   * unsent: the server confirmed that it has no answer for this message, so it can be sent again.
   * unknown: the server cannot be reached, so nobody knows. Only checking is offered.
   */
  state: 'answering' | 'reconnecting' | 'unsent' | 'unknown' | 'refused'
  problem?: string
}

interface Options {
  /** Something in the cart or in the orders may have changed. */
  onChanged: () => void
  /** Returns the newest orders, or null if they cannot be read. */
  loadOrders: () => Promise<Order[] | null>
}

const POLL_MS = 1500
const GIVE_UP_MS = 45_000
const CART_TOOLS = ['add_to_cart', 'place_order', 'cancel_order']

// crypto.randomUUID only exists on HTTPS pages and localhost.
const newId = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, '0'),
  ).join('')

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => (clearTimeout(timer), resolve()), { once: true })
  })

export function useChat({ onChanged, loadOrders }: Options) {
  const [exchanges, setExchanges] = useState<Exchange[] | null>(null)
  const [current, setCurrent] = useState<Current | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [cloud, setCloud] = useState<string[]>([])
  /** An order that was found after its confirmation got no answer */
  const [foundOrder, setFoundOrder] = useState<Order | null>(null)
  const busy = useRef(false)
  const lifetime = useRef(new AbortController())
  const knownOrders = useRef(new Set<string>())

  const finish = useCallback(
    (exchange: Exchange) => {
      setExchanges((old) => [
        ...(old ?? []).filter((other) => other.request_id !== exchange.request_id),
        exchange,
      ])
      setCurrent(null)
      onChanged()
    },
    [onChanged],
  )

  /** The answer was lost. Ask the server what happened, and never send again without asking. */
  const recover = useCallback(
    async (message: ChatRequest) => {
      const { signal } = lifetime.current
      const update = (change: Partial<Current>) =>
        setCurrent((old) => ({ request: message, steps: [], draft: '', ...old, ...change }) as Current)
      update({ state: 'reconnecting', draft: '' })
      const giveUpAt = Date.now() + GIVE_UP_MS
      let missing = 0
      let reached = false
      while (!signal.aborted && (reached || Date.now() < giveUpAt)) {
        try {
          const state = await request<ChatState>('GET', '/chat')
          if (signal.aborted) return
          const answered = state.exchanges.find((one) => one.request_id === message.request_id)
          if (answered) {
            finish(answered)
            return
          }
          reached = state.running === message.request_id
          if (reached) {
            missing = 0
            update({ state: 'answering' })
          } else if (++missing === 2) {
            // The message may still have placed an order, for example if the server restarted.
            const orders = message.confirms ? await loadOrders() : []
            if (signal.aborted) return
            if (!orders) {
              missing = 0
            } else {
              const placed = orders.find((order) => !knownOrders.current.has(order.order_id))
              onChanged()
              if (placed || !message.message) {
                setCurrent(null)
                setFoundOrder(placed ?? null)
              } else {
                update({ state: 'unsent' })
              }
              return
            }
          }
        } catch (error) {
          if (error instanceof ApiError) {
            update({ state: 'refused', problem: error.message })
            return
          }
          if (reached) update({ state: 'reconnecting' })
          reached = false
        }
        await pause(POLL_MS, signal)
      }
      if (!signal.aborted) update({ state: 'unknown' })
    },
    [finish, loadOrders, onChanged],
  )

  const guarded = useCallback(async (work: () => Promise<void>) => {
    if (busy.current) return false
    busy.current = true
    try {
      await work()
    } finally {
      busy.current = false
    }
    return true
  }, [])

  const deliver = useCallback(
    async (message: ChatRequest) => {
      const { signal } = lifetime.current
      setFoundOrder(null)
      setCurrent({ request: message, steps: [], draft: '', state: 'answering' })
      const update = (change: (old: Current) => Partial<Current>) =>
        setCurrent((old) => old && { ...old, ...change(old) })
      try {
        if (message.confirms) {
          // Remember which orders exist, to recognize a new one if the answer gets lost.
          const orders = await loadOrders()
          if (!orders) {
            // Not sent at all, because its result could not be checked if the answer got lost.
            update(() => ({ state: 'unsent' }))
            return
          }
          knownOrders.current = new Set(orders.map((order) => order.order_id))
        }
        const reply = await streamChat(
          message,
          (event) => {
            if (event.type === 'draft') update(() => ({ draft: event.text }))
            if (event.type !== 'tool') return
            const { tool, state, ok } = event
            update(({ steps }) => ({
              steps:
                state === 'started'
                  ? [...steps, { tool, ok: null }]
                  : steps.map((step, at) => (at === steps.length - 1 ? { tool, ok: !!ok } : step)),
            }))
            if (state === 'done' && CART_TOOLS.includes(tool)) onChanged()
          },
          signal,
        )
        finish({ request_id: message.request_id, message: message.message, reply })
      } catch (error) {
        if (signal.aborted) return
        if (error instanceof ApiError) {
          update(() => ({ state: 'refused', problem: error.message }))
        } else {
          await recover(message)
        }
      }
    },
    [finish, loadOrders, onChanged, recover],
  )

  const load = useCallback(async () => {
    setLoadFailed(false)
    try {
      const state = await request<ChatState>('GET', '/chat')
      setExchanges(state.exchanges)
      setCloud(state.cloud ?? [])
      const running = state.running
      if (running) {
        // The page was reloaded during an answer.
        await guarded(() => recover({ message: '', request_id: running }))
      }
    } catch {
      setLoadFailed(true)
    }
  }, [guarded, recover])

  useEffect(() => {
    lifetime.current = new AbortController()
    return () => lifetime.current.abort()
  }, [])

  const send = (message: string, extra: Pick<ChatRequest, 'confirms' | 'review_order'> = {}) =>
    guarded(() => deliver({ message, request_id: newId(), ...extra }))

  /** Send the same message again. Its ID is unchanged, so the server never acts on it twice. */
  const sendAgain = () => current && guarded(() => deliver(current.request))
  const checkAgain = () => current && guarded(() => recover(current.request))

  const startOver = () =>
    guarded(async () => {
      try {
        await request('DELETE', '/chat')
        setExchanges([])
        setCurrent(null)
        setFoundOrder(null)
      } catch {
        setLoadFailed(true)
      }
    })

  const waiting = current?.state === 'answering' || current?.state === 'reconnecting'
  return {
    exchanges,
    current,
    waiting,
    loadFailed,
    cloud,
    foundOrder,
    load,
    send,
    sendAgain,
    checkAgain,
    startOver,
    dismiss: () => setCurrent(null),
  }
}

export type Chat = ReturnType<typeof useChat>
