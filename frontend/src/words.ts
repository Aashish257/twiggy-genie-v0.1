import type { Dish, Limits, Profile, RememberedOrder } from './types.ts'

export const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

export const DIETS = [
  { value: 'veg', label: 'Vegetarian', hint: 'No meat, fish or egg' },
  { value: 'jain', label: 'Jain', hint: 'Jain-friendly dishes only' },
  { value: 'eggetarian', label: 'Eggetarian', hint: 'Vegetarian, plus egg' },
  { value: 'nonveg', label: 'Non-vegetarian', hint: 'Everything' },
] as const

export const ALLERGENS = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'egg', label: 'Egg' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'soy', label: 'Soy' },
  { value: 'tree_nut', label: 'Tree nuts' },
]

export const allergenLabel = (value: string) =>
  ALLERGENS.find((allergen) => allergen.value === value)?.label ?? value

/** What the restaurant lists. An empty list is not a promise, so it is said in words. */
export const contents = (dish: Dish) =>
  dish.allergens.length > 0
    ? `Contains ${dish.allergens.map((name) => allergenLabel(name).toLowerCase()).join(', ')}`
    : 'No allergens listed'

export const ALLERGEN_NOTE = 'Allergens are as listed by the restaurant. Traces are not covered.'

/** What the user asked for in this order, beyond the profile */
export function statedRules(limits: Limits, profile: Profile): string[] {
  const allergens = limits.allergens.filter((name) => !profile.allergens.includes(name))
  const diet = limits.diet !== profile.diet && DIETS.find((one) => one.value === limits.diet)
  return [
    limits.max_total !== null && `at most ${rupees(limits.max_total)}`,
    diet && diet.label,
    ...allergens.map((name) => `no ${allergenLabel(name).toLowerCase()}`),
  ].filter((rule) => typeof rule === 'string')
}

const SPICE = ['Not spicy', 'Mild', 'Mild', 'Medium spicy', 'Hot', 'Very hot']
export const spiceText = (level: number) => SPICE[level] ?? 'Very hot'

export const VEG_LABEL: Record<Dish['veg_type'], string> = {
  veg: 'Vegetarian',
  egg: 'Contains egg',
  nonveg: 'Non-vegetarian',
}

const PROBLEMS: Record<string, string> = {
  restaurant_closed: 'The restaurant is closed right now',
  outside_delivery_area: 'Does not deliver to you',
  conflicts_with_diet: 'Does not fit your diet',
  contains_allergen: 'Contains something you avoid',
  over_request_limit: 'Over the limit you set for this order',
  unverified_allergy: "You mentioned an allergy or food rule that is still open, or that the menus can't answer. Tell Genie which it is, or ask the restaurant.",
}
export const problemText = (reason: string) => PROBLEMS[reason] ?? 'Not available right now'

const STEPS: Record<string, [doing: string, done: string]> = {
  search_restaurants: ['Searching menus near you', 'Searched menus near you'],
  get_menu: ['Reading the menu', 'Read the menu'],
  add_to_cart: ['Updating your cart', 'Updated your cart'],
  view_cart: ['Checking your cart', 'Checked your cart'],
  check_restrictions: ['Checking your cart for allergens and diet', 'Checked your cart for allergens and diet'],
  preview_order: ['Checking prices and availability', 'Checked prices and availability'],
  place_order: ['Placing your order', 'Sent your order'],
  track_order: ['Checking your order', 'Checked your order'],
  cancel_order: ['Cancelling your order', 'Asked to cancel your order'],
}
export const stepText = (tool: string, ok: boolean | null) => {
  const [doing, done] = STEPS[tool] ?? ['Working', 'Worked on your request']
  if (ok === null) return doing
  return ok ? done : `${doing}: not possible`
}

export const ORDER_STAGES = [
  { status: 'PLACED', label: 'Placed' },
  { status: 'ACCEPTED', label: 'Accepted' },
  { status: 'PREPARING', label: 'Preparing' },
  { status: 'OUT_FOR_DELIVERY', label: 'On the way' },
  { status: 'DELIVERED', label: 'Delivered' },
]

export const ORDER_HEADLINES: Record<string, string> = {
  PLACED: 'Order placed',
  ACCEPTED: 'Restaurant accepted your order',
  PREPARING: 'Your food is being prepared',
  OUT_FOR_DELIVERY: 'Your food is on the way',
  DELIVERED: 'Delivered. Enjoy your meal!',
  CANCELLED: 'Order cancelled',
}

/** The same in a word or two, for the label on an order */
export const ORDER_LABELS: Record<string, string> = {
  PLACED: 'Order placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'On the way',
  DELIVERED: 'Delivered',
  CANCELLED: 'Order cancelled',
}

export const isActive = (status: string) => status !== 'DELIVERED' && status !== 'CANCELLED'

// Dishes that restaurants in each city really have: for everyone, then with meat
const LOCAL: Record<string, [veg: string, alsoVeg: string, meat: string]> = {
  Bengaluru: ['A masala dosa under ₹400', 'Veg hakka noodles under ₹400', 'Butter chicken under ₹500'],
  Mumbai: ['A masala dosa under ₹400', 'Veg hakka noodles under ₹400', 'Chicken biryani under ₹500'],
  Delhi: ['Paneer butter masala under ₹400', 'Veg hakka noodles under ₹400', 'Butter chicken under ₹500'],
  Hyderabad: ['A masala dosa under ₹400', 'A veg thali under ₹500', 'Chicken biryani under ₹500'],
  Chennai: ['A masala dosa under ₹400', 'A veg thali under ₹500', 'Chicken biryani under ₹500'],
  Pune: ['A masala dosa under ₹400', 'Veg hakka noodles under ₹400', 'Butter chicken under ₹500'],
}

export function ideas({ diet, city }: Profile): string[] {
  const quick = 'Something quick and not too spicy'
  if (diet === 'jain') return ['A Jain-friendly dinner under ₹500', quick, 'A light snack under ₹300']
  const [veg, alsoVeg, meat] = LOCAL[city] ?? LOCAL.Bengaluru
  return diet === 'nonveg' ? [meat, veg, quick] : [veg, alsoVeg, quick]
}

export const itemsInWords = ({ items }: RememberedOrder) =>
  items.map((item) => `${item.quantity} × ${item.name}`).join(', ')

export const orderInWords = (order: RememberedOrder) => `${itemsInWords(order)} from ${order.restaurant_name}`

export const rupees = (amount: number) => `₹${amount.toLocaleString('en-IN')}`

export const clock = (time: string) =>
  new Date(time).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })

export const dayAndTime = (time: string) =>
  new Date(time).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

export const count = (number: number, word: string) => `${number} ${word}${number === 1 ? '' : 's'}`

export const NO_CONNECTION = "We can't reach Twiggy. Check your connection and try again."
