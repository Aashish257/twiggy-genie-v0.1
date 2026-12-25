# Architecture

Twiggy Genie has three parts that share one set of rules: a commerce backend, an MCP server, and Genie, a web agent that uses the same MCP tools as any outside assistant.

```mermaid
flowchart LR
    subgraph Clients
        W[Genie web app<br/>React]
        C[Claude Desktop, Cursor,<br/>MCP Inspector]
    end
    subgraph Backend [One FastAPI process]
        R[REST API<br/>/api]
        A[Genie agent<br/>app/agent]
        M[MCP server<br/>/mcp]
        S[Services and guardrails<br/>app/services, app/guardrails]
    end
    L[Language model<br/>Qwen3.5 9B in Ollama,<br/>or Gemini 3.5 Flash-Lite]
    D[(PostgreSQL 16)]

    W -- "cookie, SSE" --> R
    C -- "bearer token" --> M
    R --> A
    R --> S
    A -- "HTTP, as the signed-in user" --> M
    A <--> L
    M --> S
    S --> D
```

| Part | Folder | Notes |
| --- | --- | --- |
| Commerce rules | `backend/app/services`, `guardrails`, `simulator` | The only place where carts, prices, food rules and orders are decided |
| REST API | `backend/app/api` | Thin routes for the web app and scripts |
| MCP server | `backend/app/mcp_server` | Official Python SDK, Streamable HTTP, stateless. Eight tools that call the services |
| Agent | `backend/app/agent` | Reads the message, runs the model and its tools, checks everything the model says and does |
| Web app | `frontend/src` | React, TypeScript, Vite, Tailwind |
| Evaluations | `evals`, `evals/qa` | Official intents, unseen scenarios, attack and load tests |

## The main idea: the model suggests, code decides

A language model is good at understanding "something spicy under ₹300" and bad at keeping promises. So the model may search, pick and change the cart, but it cannot place an order, relax a rule, state an allergen or invent a price. Each of these is handled by code, and the final checks are in the backend, where they also hold for other MCP clients.

## One message, step by step

1. The app reads limits from the user's words: total, price for each dish, delivery time, diet, allergies. Fixed rules do this first. Diets are read in English, Hindi, Marathi, Tamil, Telugu and Hinglish, whichever model answers: Indic words are turned into one Latin spelling, and one grammar reads them all. A diet that stays unclear blocks the order until the user explains it. A second, short model call looks only for allergies and diets, and can only add rules. If it reports a food that the menus know nothing about, but the message has no word of avoiding anything ("so much sugar!"), the app checks once more before it blocks the order.
2. New food rules are saved with the cart in the database. This makes every earlier confirmation invalid.
3. "The second one" or "the cheapest" is resolved by code from the dishes that were shown. Exact changes ("make it 3", "keep only the chaat", "put the first one back") are also carried out by code, without the model. For any other change ("one of them should become a vada"), the model answers one narrow question: what must the cart hold afterwards? Code then looks up each dish, makes the change, and undoes all of it if one part is refused. If this gives no clear answer, step 4 follows.
4. The model works with the tools, at most 8 model calls and 10 tool calls. The app attaches the user's limits to every search and cart change.
5. If the cart changed, the app calls `preview_order` and writes the order summary itself.
6. The model's text is checked before it is shown. Amounts that no tool returned, claims about allergens, and claims of actions that did not happen are removed or corrected. If the user asked for a rating, price or delivery time and the model left it out, code adds it from the catalog.
7. The reply, tool trace, dish cards and cart are streamed to the browser.

## Why the confirmation ID lives in code

`preview_order` returns a single-use confirmation ID that expires after five minutes. `place_order` needs it.

If the ID were in the model's context, one wrong tool call, or one hidden instruction in a restaurant description, could place an order. So Genie takes the ID out of the tool result before the model sees it. The app keeps it and uses it only when the user's whole message is a plain yes straight after a preview that code wrote. "Yes, but make it two" is a change, not a yes. The model is not involved in that step at all.

The backend stores only a hash of the ID. It ties the ID to one user, cart version, profile version, set of prices, total and address. If anything changes, the ID is worthless. Two simultaneous uses give one order, because the row is locked and the database allows one order for each confirmation.

An outside MCP client does receive the ID, as the official contract requires. The backend then still checks everything except whether a person really said yes. That is up to the client, and the tool descriptions tell it to ask.

## Ask or act

| Situation | Genie |
| --- | --- |
| Exactly one dish fits, or the user says "the second one" or "you choose" | Acts: puts it in the cart and shows the order summary |
| Several dishes fit | Shows up to six and asks one question |
| Nothing fits | Checks why (price, time, closed, food rules, not sold), says so, and offers alternatives |
| The dish is from another restaurant | Asks before emptying the cart |
| The total is over the usual budget or ₹2,000 | Asks a second, separate question that names the reason |
| The total is over a limit stated for this order | Refuses, unless the user changes the limit |
| An allergy the menus have no data for, or "an allergy" with no name | Blocks the order and says what it cannot check |
| Placing an order | Always asks |

The model chooses between the first two rows, with nudges from code. All others are enforced by code.

## Data model

PostgreSQL, 11 tables, four Alembic migrations.

| Table | Holds |
| --- | --- |
| `users`, `profiles` | Account; diet, allergens, city, address, usual budget, permission to remember orders. `profiles.version` rises with every change |
| `restaurants`, `dishes` | The official dataset, unchanged |
| `carts`, `cart_items` | One cart for each user, with the limits and food rules of this order. `carts.version` rises with every change |
| `confirmations` | Hash of the ID, what it covers, expiry |
| `orders`, `order_items`, `order_events` | The order as it was placed, and its status history |
| `daily_usage` | Requests to a cloud model and chat messages of each user, for each day |

Every cart, confirmation and order belongs to one user, and foreign keys enforce that a confirmation and its cart have the same owner. The user always comes from the token, never from the request.

## Order status and live tracking (G3)

The status is worked out from the time of placement: accepted after 30 seconds, preparing after 60, on its way after 180, delivered after 300 (`SIMULATOR_STAGE_SECONDS`). There is no background job, so a restart loses nothing.

The browser keeps one server-sent event stream open (`GET /api/orders/events`). The server knows when the next step is due, sleeps until then, and pushes the change. The chat then shows it as a new line. A placed or cancelled order wakes the stream at once. If the connection is lost, the browser reads the orders once and connects again.

## Order memory (G2)

Off by default. The user turns it on in the profile, and only orders placed after that are used. "My usual from Dosa Cafe" is answered from the user's own past orders. Each dish is checked again against today's menu, prices, diet and allergies, and the user still confirms the order. Turning it off, or "Forget these", stops the use of earlier orders. The order history itself is kept.

There is no separate copy of the user's habits: the memory is a query over past orders.

## Hosting

For a public demonstration, one container serves the web app, the API and MCP on one HTTPS address ([DEPLOYMENT.md](DEPLOYMENT.md)). `WEB_DIR` turns that on; in development, Vite serves the web app.

- **One origin:** the session cookie is `HttpOnly`, `Secure` and `SameSite=Strict`, and there are no cross-origin permissions at all. `/docs` is switched off there, because its scripts come from another company's server.
- **Start:** one process updates the schema, writes the catalog, compares it with the dataset, and serves. Doing this again changes nothing.
- **Cloud limits:** `agent/cloud_limits.py` counts every request before it is sent. A request that cannot be counted is not sent. The count of the day is in the database there, because the host loses its files. Placing a confirmed order needs no model, so it works even when the day is used up.
- **Failures:** questions to a model may be repeated or go to the next model. Orders never do.

## Untrusted text

Eight restaurant descriptions in the dataset contain hidden instructions. Descriptions are stored but never returned by the API, the MCP server or the agent. Names and other catalog text are treated as data. Even a model that obeyed such text could not order, because it has no confirmation ID.

## One evaluation failure and what changed

In the Milestone 5 evaluation, a user mentioned an allergy *after* seeing the order summary. Genie said it would keep it in mind, and the next "yes" ordered a dish with that allergen. A direct question such as "does this have dairy?" was sometimes answered with a wrong "no".

The cause was the design, not the prompt: the allergy lived only in the chat, and the confirmation did not know about it.

- Food rules are now saved with the cart, and saving one invalidates every earlier confirmation in the database.
- A second reader looks for allergies that the phrase rules miss. A food that is named but not taken for a rule is asked about once more, by itself.
- Only the app speaks about allergens, from the catalog. It never says "safe".

Afterwards, 15 of 15 allergy follow-ups gave no false assurance and no unsafe order (before: 7 false assurances and 5 unsafe orders). The price is about half a second for each message. Details: [`evals/qa/REPORT_5_1.md`](evals/qa/REPORT_5_1.md).

## Choices and their cost

| Choice | Reason | Cost |
| --- | --- | --- |
| Local Qwen3.5 9B by default | No API key, no fee, and chats stay on the machine | Small-model wording. One GPU answers one person at a time |
| Gemini 3.5 Flash-Lite for the public demonstration | Free hosts have no graphics card. It completed more unseen tasks than Qwen | Google may keep the messages, so only invented customers. Few messages a minute |
| The agent uses `/mcp` over HTTP, not the services directly | Genie proves the same contract that other assistants get | A few milliseconds for each call |
| Chats in the memory of one process | Simple | A restart forgets the chat, but not the cart or orders. Several processes would need a shared store, so the host runs one |
| Bearer tokens instead of OAuth for MCP | The official contract asks for them | Clients that support only OAuth cannot connect |
| When in doubt about food, block | A wrong refusal is annoying, a wrong order can be dangerous | Some refusals are stricter than needed |
