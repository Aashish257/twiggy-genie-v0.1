# Demonstration

About five minutes. Follow the installation steps in the [README](../README.md) first, then open the web app.

**Preparation:** create an account: vegetarian, allergic to peanuts, Bengaluru, usual budget ₹500. The replies come from a language model, so the wording can differ. The rules cannot. Without "each", an amount is a strict limit for the whole order, and step 3 is refused.

| Step | Type or do | Shows |
| --- | --- | --- |
| 1 | "Masala dosa under ₹300 each" | Search with limits, dish cards with allergens, the visible steps |
| 2 | "The cheapest one" | Code resolves the reference. Order summary, nothing ordered yet |
| 3 | "Make it two" | Multi-turn change, new total. It is over ₹500 |
| 4 | "yes" | A second question, because the total is over the usual budget |
| 5 | "yes" | The order is placed |
| 6 | Wait 30 to 60 seconds | Each status step appears in the chat by itself |
| 7 | "Cancel my order" | Possible until the order is on its way |
| 8 | "Paneer butter masala", then "my friend is allergic to dairy" | The rule applies at once, and an earlier summary can't be confirmed |
| 9 | Empty the cart. "Idli, and my friend is allergic to sesame", then "just order it" | The menus have no data about sesame, so the order is blocked |
| 10 | Empty the cart. "8 masala dosas" and go on to the summary | A separate approval above ₹2,000 |
| 11 | Profile: turn on "Remember my orders". Order something, then start a new chat: "my usual" | Order memory, only with permission |

**With an outside assistant:** follow [MCP.md](MCP.md) with MCP Inspector. Call `place_order` with an invented ID to see the refusal.

**Without the web app:**

```bash
curl -s -X POST http://localhost:8000/api/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"message": "order something spicy under 300"}'
```
