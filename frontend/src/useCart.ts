import { useCallback, useRef, useState } from 'react'
import { ApiError, request } from './api.ts'
import type { Cart, Dish, Limits, Preview, Restaurant } from './types.ts'
import { NO_CONNECTION, rupees } from './words.ts'

/** Something only the user can decide before a dish is added */
export interface CartQuestion {
  title: string
  text: string
  accept: string
  onAccept: () => void
}

interface Change {
  dish_id: string
  operation: 'add' | 'set' | 'remove'
  quantity?: number
  restrictions?: { diet: string | null; allergens: string[]; max_total: number | null }
  revised_max_total?: number
  start_new_cart?: boolean
}

function explain(error: unknown, dish: Dish): string {
  if (!(error instanceof ApiError)) return `${NO_CONNECTION} Your cart may not have changed.`
  if (error.reasons.includes('quantity_limit')) return 'You can order at most 50 of one dish.'
  if (error.reasons.includes('contains_allergen'))
    return `${dish.name} contains something you avoid, so it was not added.`
  if (error.reasons.includes('conflicts_with_diet'))
    return `${dish.name} does not fit your diet, so it was not added.`
  if (error.reasons.length) return `${dish.name} can't be ordered right now.`
  return error.message
}

/** False if the cart was changed after this preview was made */
export function matchesCart(preview: Preview, cart: Cart | null): boolean {
  if (!cart) return true // Unknown. The server checks again before it places anything.
  const quantities = new Map(cart.items.map((item) => [item.dish.id, item.quantity]))
  return (
    cart.total === preview.total &&
    !cart.problems.length &&
    JSON.stringify(cart.limits) === JSON.stringify(preview.limits) &&
    cart.items.length === preview.items.length &&
    preview.items.every((item) => quantities.get(item.dish.id) === item.quantity)
  )
}

export function useCart() {
  const [cart, setCart] = useState<Cart | null>(null)
  const [busyDish, setBusyDish] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [question, setQuestion] = useState<CartQuestion | null>(null)
  const working = useRef(false)

  const refresh = useCallback(async () => {
    try {
      const latest = await request<Cart>('GET', '/cart')
      setCart(latest)
      setError(null)
      return latest
    } catch {
      setError("We couldn't load your cart.")
      return null
    }
  }, [])

  const run = useCallback(
    async (dishId: string, work: () => Promise<Cart>, onError: (error: unknown, latest: Cart | null) => void) => {
      if (working.current) return // One change at a time, so a double click counts once.
      working.current = true
      setBusyDish(dishId)
      setError(null)
      try {
        setCart(await work())
      } catch (problem) {
        // The change may have been made although its answer was lost.
        onError(problem, await refresh())
      } finally {
        working.current = false
        setBusyDish(null)
      }
    },
    [refresh],
  )

  const change = (dish: Dish, restaurant: Restaurant | null, body: Change) => {
    return run(
      dish.id,
      () => request<Cart>('POST', '/cart/items', body),
      (problem, latest) => {
        // The cart may have changed since this page last loaded it.
        const now = latest ?? cart
        const total = now?.total ?? 0
        const inCart = now?.items.find((item) => item.dish.id === dish.id)?.quantity ?? 0
        const reasons = problem instanceof ApiError ? problem.reasons : []
        if (reasons.includes('different_restaurant')) {
          setQuestion({
            title: 'Start a new cart?',
            text: `Your cart has dishes from ${now?.restaurant?.name ?? 'another restaurant'}. An order can only come from one restaurant. Adding ${dish.name} from ${restaurant?.name ?? 'this restaurant'} empties your cart first.`,
            accept: 'Empty cart and add',
            onAccept: () => void change(dish, restaurant, { ...body, start_new_cart: true }),
          })
        } else if (reasons.includes('over_request_limit')) {
          const added = body.operation === 'add' ? (body.quantity ?? 1) : (body.quantity ?? 0) - inCart
          const needed = (body.start_new_cart ? 0 : total) + added * dish.price
          const limit = now?.limits.max_total ?? body.restrictions?.max_total
          setQuestion({
            title: 'Raise your limit?',
            text: `This brings your cart to ${rupees(needed)}${limit ? `, over the ${rupees(limit)} limit you set for this order` : ', over the limit you set for this order'}.`,
            accept: `Raise limit to ${rupees(needed)}`,
            onAccept: () => void change(dish, restaurant, { ...body, revised_max_total: needed }),
          })
        } else {
          setError(explain(problem, dish))
        }
      },
    )
  }

  /** Add a recommended dish, keeping the limits that the user stated in the chat. */
  const add = (dish: Dish, restaurant: Restaurant, limits: Limits) =>
    change(dish, restaurant, {
      dish_id: dish.id,
      operation: 'add',
      quantity: 1,
      restrictions: { diet: limits.diet, allergens: limits.allergens, max_total: limits.max_total },
    })

  const setQuantity = (dish: Dish, quantity: number) =>
    change(
      dish,
      cart?.restaurant ?? null,
      quantity > 0
        ? { dish_id: dish.id, operation: 'set', quantity }
        : { dish_id: dish.id, operation: 'remove' },
    )

  const clear = () =>
    run(
      'all',
      async () => {
        await request('DELETE', '/cart')
        return request<Cart>('GET', '/cart')
      },
      () => setError(`${NO_CONNECTION} Your cart may not be empty yet.`),
    )

  return {
    cart,
    busyDish,
    error,
    question,
    refresh,
    add,
    setQuantity,
    clear,
    closeQuestion: () => setQuestion(null),
  }
}

export type CartActions = ReturnType<typeof useCart>
