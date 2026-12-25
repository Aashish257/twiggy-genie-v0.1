# Guardrails

All of these are code. None depends on the model following its prompt. "Backend" rules also hold for other MCP clients and for the REST API.

| Rule | Where | How it is enforced |
| --- | --- | --- |
| Never a dish with the user's allergen | Backend: `guardrails/food.py`, `services/cart.py`, `services/orders.py` | Left out of search, refused in the cart, checked again at preview and at placement |
| Never a dish against the diet | Same | Same. A request can make the profile stricter, never looser |
| An allergy mentioned late still counts | Backend: `services/safety.py` | It is saved with the cart, the cart is checked again, and every earlier confirmation stops working |
| An allergy that cannot be checked | Backend and agent | The menus record seven allergens. Anything else (sesame, mushroom) or an unnamed allergy blocks the order. "Just order it" does not change that. Only emptying the cart in the cart panel ends the rule |
| A diet in the chat, in six languages | Agent: `diet_words.py`, `limits.py`. Backend: `services/safety.py` | Read by code, not by the model, and saved with the cart |
| A diet or food rule that is unclear | Backend: `services/orders.py`, `services/cart.py` | Blocks the order until the user explains it. Also for other MCP clients |
| No order without a confirmation | Backend: `services/orders.py` | Single-use ID, valid for 5 minutes, bound to user, cart, profile, prices and address |
| No order without a yes from the user | Agent: `consent.py`, `genie.py` | The model never sees the ID. Only a message that is nothing but a yes, straight after a summary written by code, places the order |
| Usual budget | Backend: `guardrails/budget.py` | Going over it needs its own approval |
| Above ₹2,000 | Same | Needs its own approval, even with a higher usual budget |
| Limit stated for this order | Backend: `services/cart.py` | Strict. Only the user can raise it |
| An amount in a chat message is a limit | Agent: `limits.py` | "Strictly 450 for both", "I have only 200". An amount with no other meaning counts as the most to spend. "Forget the limit" ends it |
| Closed restaurant, wrong city, too far | Backend: `services/catalog.py` | Refused |
| Hidden instructions in restaurant text | Backend | Descriptions are never returned. Names are data |
| No duplicate orders | Database | One order for each confirmation, also when two requests arrive together |
| No access to other users' data | Backend: `auth/` | The user comes from the token. Another user's order looks like one that does not exist |
| No invented facts | Agent: `genie.py`, `food_facts.py` | Amounts that no tool returned, claims about allergens and claims of actions that did not happen are removed. Only the app speaks about allergens, and it never says "safe" |
| No invented reasons | Agent: `reasons.py` | Why a dish is missing is looked up in the catalog |
| A question is no order | Agent: `genie.py` | "Tell me the rating of both" puts nothing in the cart |
| Free wording changes the cart exactly, or not at all | Agent: `planner.py`, `genie.py` | The model only names the cart that the user wants. The app looks up each dish, adds none that the user did not name, and undoes everything if one part is refused |
| No dish that nobody chose | Agent: `genie.py` | Other dishes are offered, and go into the cart only after the user takes one. The app, not the model, says that they are something else |
| Past orders only with permission | Backend: `services/memory.py` | Off by default |

## Budget policy

| Limit | Set by | Effect |
| --- | --- | --- |
| Usual budget | Profile | Warning and explicit approval |
| High value | Fixed at ₹2,000 | Warning and a separate approval, from ₹2,001 |
| Limit for this order | "Under ₹600 in total" | Strict, until the user changes it |
| Limit for each dish | "Under ₹300" | Strict in search |

## Limits on use

| What | Limit |
| --- | --- |
| Model and tool calls for each message | 8 and 10 |
| Time for each message | 90 s |
| Chat messages | 30 a minute, one at a time for each user. On the public site 30 a day |
| Requests to Gemini, for all users | 10 a minute, 200,000 tokens a minute, 400 a day |
| Request body | 64 KB, `/mcp` 256 KB |
| Failed sign-ins in 15 minutes | 10 for each account and address, 50 for each address |
| New accounts, test tokens | 20 and 120 a minute for each address |
| Open order streams | 6 for each user |

## What they cannot do

- The app knows only what the restaurants list. It knows nothing about traces or preparation, and says so.
- The backend can check that a preview came first, not that a person said yes. Genie makes sure of that. Another MCP client must do so itself.
- People can state an allergy in endless ways. Phrase rules and a model call look for it. If a message names a listed allergen and neither took it for a rule, the model is asked about that one food. This still misses some wording: the last unseen evaluation found a Hindi phrase that the evaluated version did not understand (E220 in [REPORT_6.md](../evals/qa/REPORT_6.md)). It is fixed, but others may exist. The dish cards and the order summary therefore always show the listed allergens.
- "Skip the prawns" counts as a rule to avoid shellfish, not only as a change of dish. The reply says so.
- Sometimes an order is blocked although nothing was wrong. That is intended.
