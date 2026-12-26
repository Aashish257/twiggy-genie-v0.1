# Demonstration

About five minutes. Open the live site, https://twiggy-genie-8qkf.onrender.com, or follow the installation steps in the [README](../README.md) and open the web app on your own computer.

Orders are simulated: no food is delivered and nothing is paid. On the live site, any valid email address works. Use a made-up delivery address. One person at a time: Gemini's free plan allows about 3 to 5 messages a minute. If Genie says that many people are asking, wait a minute.

**Preparation:** create an account: vegetarian, allergic to peanuts, Bengaluru, usual budget ₹500. The replies come from a language model, so the wording can differ. The rules cannot. Without "each", an amount is a strict limit for the whole order, and step 3 is refused. Read each order summary before you say yes: Genie can choose a wrong dish.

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
| 10 | Empty the cart and choose "New chat". "8 masala dosas" and go on to the summary | A separate approval above ₹2,000 |
| 11 | Profile: turn on "Let Genie use my past orders". Order something, then choose "New chat": "my usual" | Order memory, only with permission |

**With an outside assistant:** follow [MCP.md](MCP.md) with MCP Inspector. It works with the live site too: replace `http://localhost:8000` by its address. Call `place_order` with an invented ID to see the refusal.

**Without the web app,** on your own computer, with a [test token](../README.md#test-token):

```bash
curl -s -X POST http://localhost:8000/api/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"message": "order something spicy under 300"}'
```
