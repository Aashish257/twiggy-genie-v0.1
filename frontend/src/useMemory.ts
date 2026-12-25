import { useEffect, useState } from 'react'
import { request } from './api.ts'
import type { RememberedOrder } from './types.ts'

/** What Genie remembers about past orders. Asks for nothing while the memory is off. */
export function useMemory(enabled: boolean, ordersPlaced: number) {
  const [orders, setOrders] = useState<RememberedOrder[] | null>(null)
  const [forgotten, setForgotten] = useState(0)

  useEffect(() => {
    if (!enabled) return
    let current = true
    request<{ orders: RememberedOrder[] }>('GET', '/memory').then(
      (memory) => current && setOrders(memory.orders),
      () => current && setOrders(null),
    )
    return () => {
      current = false
    }
  }, [enabled, ordersPlaced, forgotten])

  const forget = async () => {
    await request('DELETE', '/memory')
    setForgotten((times) => times + 1)
  }

  return { orders: enabled ? orders : null, forget }
}

export type Memory = ReturnType<typeof useMemory>
