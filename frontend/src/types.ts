// The shapes the backend sends. Prices, totals and statuses always come from here.

export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export interface Restaurant {
  id: string
  name: string
  cuisine: string
  rating: number
}

export interface Dish {
  id: string
  name: string
  veg_type: 'veg' | 'egg' | 'nonveg'
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  price: number
  rating: number
  eta_minutes: number | null
}

export interface FoundDish {
  dish: Dish
  restaurant: Restaurant
}

export interface CartItem {
  dish: Dish
  quantity: number
  line_total: number
  unavailable_reasons: string[]
}

export interface Limits {
  diet: string | null
  allergens: string[]
  /** Allergies and foods that the menus say nothing about. They block ordering. */
  unverified?: string[]
  max_total: number | null
}

export interface Cart {
  version: number
  restaurant: Restaurant | null
  items: CartItem[]
  item_count: number
  total: number
  eta_minutes: number | null
  limits: Limits
  problems: string[]
  approvals_needed: string[]
  ready_for_preview: boolean
}

export interface Preview {
  /** Names this exact question. A confirm button sends it back. */
  ref: string
  expires_at: string
  restaurant: Restaurant
  items: CartItem[]
  total: number
  eta_minutes: number
  delivery_address: string | null
  delivery_city: string
  approvals_needed: string[]
  /** What the user asked for in this order, on top of the profile */
  limits: Limits
}

export interface Order {
  order_id: string
  status: string
  can_cancel: boolean
  restaurant_name: string
  items: { dish_id: string; name: string; unit_price: number; quantity: number; line_total: number }[]
  total: number
  delivery_address: string | null
  delivery_city: string
  placed_at: string
  history: { status: string; at: string }[]
}

export interface ChatReply {
  note: string
  preview: Preview | null
  uncertain: boolean
  dishes: FoundDish[]
  dishes_are_alternatives: boolean
  limits: Limits & { max_price: number | null; max_eta: number | null }
  awaiting: 'confirmation' | 'budget_approval' | null
  order: Order | null
  error: string | null
  tool_calls: { tool: string; ok: boolean }[]
}

export interface ChatState {
  running: string | null
  exchanges: { request_id: string; message: string; reply: ChatReply }[]
  /** The companies that receive the messages. Empty if the model runs on our own computer. */
  cloud?: string[]
}

export interface ChatRequest {
  message: string
  request_id: string
  confirms?: string
  review_order?: boolean
}

export type ChatEvent =
  | { type: 'tool'; tool: string; state: 'started' | 'done'; ok?: boolean }
  | { type: 'draft'; text: string }
  | { type: 'done'; reply: ChatReply }
  | { type: 'failed' }

export interface Profile {
  diet: Diet
  city: string
  allergens: string[]
  address: string | null
  default_budget: number | null
  /** Whether Genie may look at past orders. Off until the user switches it on. */
  remember_orders: boolean
}

export interface RememberedOrder {
  restaurant_id: string
  restaurant_name: string
  items: { dish_id: string; name: string; quantity: number }[]
  times: number
  last_ordered_at: string
}

export type OrderEvent = { type: 'orders'; orders: Order[] } | { type: 'end' }
