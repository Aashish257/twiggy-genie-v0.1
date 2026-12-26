# MCP server

Endpoint: `https://twiggy-genie-8qkf.onrender.com/mcp`, or `http://localhost:8000/mcp` on your own computer · Transport: Streamable HTTP, stateless · Sign-in: `Authorization: Bearer <token>`

The token decides who the user is. A user ID in the arguments is an error.

## Get a test token

The commands on this page use your own computer. For the live site, replace `http://localhost:8000` by `https://twiggy-genie-8qkf.onrender.com`.

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["token"])')
```

Each call creates a new user with that profile. The token is valid for 24 hours.

## Connect a client

**MCP Inspector** (tested with 1.0.9 and 2.20.0):

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list

npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/call \
  --tool-name search_restaurants --tool-arg query=dosa --tool-arg max_price=300
```

**Cursor and other clients that can send headers** (not tested by us), for example in `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

Clients that support only OAuth sign-in cannot connect. When the server runs under another host name, add that name to `MCP_ALLOWED_HOSTS`, or it answers 421.

## Tools

| Tool | Arguments (required in bold) | Returns |
| --- | --- | --- |
| `search_restaurants` | `query`, `cuisine`, `diet`, `exclude_allergens`, `min_price`, `max_price`, `max_eta`, `min_rating`, `min_spice`, `max_spice`, `sort`, `limit`, `offset`, `include_closed`, `dishes_per_restaurant` | Open restaurants that deliver to the user, with matching dishes, and how many dishes the food rules hid |
| `get_menu` | **`restaurant_id`**, and the dish filters above | The dishes this user may eat, and whether the restaurant can take an order |
| `add_to_cart` | **`dish_id`**, `operation` (`add`, `set`, `remove`), `quantity`, `restrictions`, `revised_max_total`, `start_new_cart` | The cart |
| `view_cart` | None | Dishes, prices, total, limits, problems, approvals needed |
| `preview_order` | `max_total`, `revised_max_total`, `restrictions` | The exact order, `approvals_needed` and a `confirmation_id` |
| `place_order` | **`confirmation_id`**, `approvals` | The order |
| `track_order` | **`order_id`** | Status and history |
| `cancel_order` | **`order_id`** | The cancelled order |

`restrictions` is `{"diet", "allergens", "max_total", "unverified"}`: rules for this order only. They can make the profile stricter, never looser.

Every tool has typed input and output schemas. `tools/list` returns them in full.

## Ordering

```mermaid
sequenceDiagram
    participant U as User
    participant C as Assistant
    participant T as Twiggy /mcp
    U->>C: Something spicy under ₹300, no peanuts
    C->>T: search_restaurants
    T-->>C: Dishes that fit the profile and the limits
    C->>T: add_to_cart
    C->>T: preview_order
    T-->>C: Items, total, approvals_needed, confirmation_id
    C->>U: Here is your order. Shall I place it?
    U->>C: Yes
    C->>T: place_order (confirmation_id, approvals)
    T-->>C: Order, status PLACED
```

- A confirmation ID works once, for 5 minutes, for one user, and only while the cart, profile, prices and address stay the same.
- If `approvals_needed` is not empty, ask about each entry and send the approved ones in `approvals`.
- If the user mentions an allergy after the preview, call `preview_order` again with `restrictions`. The old ID stops working.

## Errors

A refused call has `isError: true` and JSON text: `{"detail": "…", "reasons": ["contains_allergen"]}`, sometimes with a hint or an `order_id`. The reasons are the same as in the [REST API](API.md#errors). They never contain internal details, tokens or the input itself.
