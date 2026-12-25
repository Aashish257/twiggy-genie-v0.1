# REST API

Base URL: `http://localhost:8000`. Interactive documentation: `/docs` (not on the public site; the schema is at `/openapi.json`). Bodies and answers are JSON. Prices are whole rupees.

## Signing in

| Client | How |
| --- | --- |
| Scripts, tests, MCP clients | `Authorization: Bearer <token>` |
| Web app | A cookie that page scripts cannot read, plus the header `X-Twiggy-App: 1` |

| Route | Body | Answer |
| --- | --- | --- |
| `POST /api/eval/token` | `diet`, `allergens`, `city`, `budget` | `{"token"}` for a new test user, valid for 24 hours |
| `POST /api/auth/signup` | `email`, `password`, `profile` | 201 and `{"token"}`, valid for 60 minutes |
| `POST /api/auth/login` | `email`, `password` | `{"token"}` |
| `GET /api/session` | | `{"profile"}`, or `{"profile": null}` for a visitor |
| `POST /api/session`, `POST /api/session/signup`, `DELETE /api/session` | As above | Sign in, sign up, sign out with the cookie |

- `diet`: `veg`, `jain`, `eggetarian`, `nonveg`
- `allergens`: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune

All routes below need a signed-in user and only ever touch that user's data.

## Profile and order memory

| Route | Purpose |
| --- | --- |
| `GET /api/profile` | Diet, allergens, city, address, coordinates, `default_budget`, `remember_orders` |
| `PATCH /api/profile` | Change any of them |
| `GET /api/memory` | Whether the memory is on, and what it holds |
| `DELETE /api/memory` | Forget these orders for "my usual". The order history stays |

## Restaurants and dishes

| Route | Purpose |
| --- | --- |
| `GET /api/restaurants` | Restaurants that deliver to the user, each with matching dishes |
| `GET /api/restaurants/{id}/menu` | One menu |
| `GET /api/dishes/{id}` | One dish, whether this user can order it, and every reason if not |

Filters: `query`, `diet`, `exclude_allergens`, `min_price`, `max_price`, `max_eta`, `min_spice`, `max_spice`, `min_rating`, `sort`, `limit`, `offset`. Restaurant search also has `cuisine`, `include_closed` and `dishes_per_restaurant`. The profile's diet and allergens always apply; a filter can only make them stricter. An unknown filter is an error.

Delivery time = preparation time + straight-line distance at 20 km/h.

## Cart

| Route | Body |
| --- | --- |
| `GET /api/cart` | |
| `POST /api/cart/items` | `dish_id`, `operation` (`add`, `set`, `remove`), `quantity` (1 to 50), `restrictions`, `revised_max_total`, `start_new_cart` |
| `PATCH /api/cart/limits` | `diet`, `allergens`, `max_total` |
| `DELETE /api/cart` | Empties the cart and ends the limits of this order |

A cart holds dishes from one restaurant. The answer always contains prices, total, delivery time, `limits`, `problems`, `approvals_needed` and `ready_for_preview`.

## Orders

| Route | Purpose |
| --- | --- |
| `POST /api/orders/preview` | Price breakdown, `approvals_needed` and a `confirmation_id`, valid once and for 5 minutes. Optional: `max_total`, `revised_max_total`, `restrictions` |
| `POST /api/orders` | `{"confirmation_id", "approvals"}` places the order (201) |
| `GET /api/orders` | Own orders, newest first |
| `GET /api/orders/{id}` | One order with its status history |
| `POST /api/orders/{id}/cancel` | Possible until the order is on its way |
| `GET /api/orders/events` | Live updates as server-sent events |

`approvals` lists what the user agreed to: `over_default_budget`, `over_2000`.

The event stream sends `{"type": "orders", ...}` at the start and after every change, and `{"type": "end"}` when the session ends. At most 6 streams for each user.

Status: `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`, or `CANCELLED`.

## Chat

| Route | Purpose |
| --- | --- |
| `POST /api/chat` | `{"message"}`, optional `request_id`. Returns the reply, order summary, dishes, tool calls and model usage |
| `POST /api/chat/stream` | The same as events: `tool`, `draft`, then `done` with the full reply, or `failed` |
| `GET /api/chat` | The chat so far |
| `DELETE /api/chat` | Start a new chat. Cart and orders stay |

One message at a time for each user. A second one gets 409.

## Health

`GET /api/live`: the process runs. `GET /api/health`: 200, or 503 without the database.

## Errors

Errors have a `detail` that a person can read. Refused cart and order requests also have `reasons`:

| Reason | Meaning |
| --- | --- |
| `contains_allergen`, `conflicts_with_diet` | The dish breaks a food rule |
| `unverified_allergy` | The user named an allergy that the menus have no data for |
| `restaurant_closed`, `outside_delivery_area` | The restaurant cannot take this order |
| `different_restaurant` | The cart already holds dishes from another restaurant |
| `over_request_limit` | Over the limit stated for this order |
| `quantity_limit`, `empty_cart` | More than 50 of a dish; nothing to order |
| `approval_required` | An approval is missing. The confirmation stays valid |
| `confirmation_invalid`, `confirmation_expired`, `confirmation_outdated`, `confirmation_used` | Get a new preview. With `confirmation_used`, `order_id` names the existing order |
| `too_late_to_cancel` | The order is on its way or delivered |

| Status | Meaning |
| --- | --- |
| 401 | Not signed in, or the token expired |
| 404 | Not found, or it belongs to somebody else |
| 409 | Refused by a rule. Nothing was changed, except that a new allergy or diet is kept |
| 413 | Body over 64 KB |
| 422 | Invalid input |
| 429 | Too many requests |
| 503 | Database not available |
