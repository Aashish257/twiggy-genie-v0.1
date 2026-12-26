# Progress

Last updated: 2026-12-26. Mark an item complete only when there is evidence for it.

**Current state:** Milestones 9.1.1 to 9.2 are finished on this computer and not committed. GitHub has `c5e89f3`, and the live site still runs the application of `489ab08`; both were checked on 26 December 2026. No defect is known that blocks the submission (`FINAL_RELEASE_REPORT.md`). Two targets of the final evaluation were missed: at most 70% of unseen tasks were completed (target 90%), and conversations with a critical violation were found twice (target 0). Both causes were repaired. The 30 unseen conversations since then broke no food rule, but only 35 to 60% of them were completed.

## Blocked or undecided

| Item | Affects | What clears it |
| --- | --- | --- |
| One error 502 and two refused messages on the live site, causes not proven | Reliability | The owner looks in the Render log. Times and words to search for: `LIVE_VALIDATION.md` |
| The free service sleeps after 15 minutes | The first request of the hidden tests | A free monitor that opens `/api/live` every 10 minutes |
| Food images are AI-generated, cut from mockups supplied by the owner (`docs/IMAGES.md`) | The public repository | The owner confirms the account they were made in, and the rules of the competition |
| Permission to publish the dataset and the problem statement | The public repository | Answer from the owner |
| Google's terms for the free plan: users of 18 or older, not in the EEA, Switzerland or the UK, not for consumer use | Who may get the address | Give it to reviewers only, or pay for the service |
| 90% of unseen tasks: not reached. The usual failure is a dish that is missing from the summary without a word | Quality of the submission | Accept it, or let code compare the summary with what was asked for |
| Whether each visitor has a limit of their own for failed sign-ins. Forged addresses do not get around it | Limits on failed sign-ins | Repeat the test in `DEPLOYMENT.md`, step 5, from a second network |
| Submission deadline and portal, and whether the repository was created after the brief unlocked | Submission | The owner checks the official page |
| GPT-OSS holdout unfinished: Groq's free plan allows 100 requests a day | Milestone 7 only | Run `evals/llm/finish_holdout.py` for about 30 hours. Not needed for the release |

## Milestone 1: Bootstrap and seed

- [x] Python 3.12 environment, pinned dependencies, React + TypeScript + Vite frontend
- [x] Backend and frontend run together
- [x] Dataset unpacked to `data/twiggy_genie_v1/`; strict validation in `backend/app/dataset.py`
- [x] `docker-compose.yml`: PostgreSQL 16 with a health check, reachable only from this machine
- [x] SQLAlchemy models for 10 tables and Alembic migration `0001`
- [x] Repeatable seed script `scripts/seed.py`
- [x] Exit gate: migrations apply, seeding twice creates no duplicates, counts match, R001 and D0001 can be fetched
- [x] Problem statement read (`PROBLEM_STATEMENT.md`) and compared with the plan

## Milestone 2.1: Authentication and user management

- [x] Sign up and log in, with Argon2id password hashes
- [x] JWT bearer authentication; the user always comes from the token, never from request data
- [x] Profile read and update: diet, allergens, city, address, coordinates, default budget
- [x] `POST /api/eval/token`, following the official contract
- [x] Input validation, rate limits and security edge cases
- [x] Unit and integration tests; full regression run

| Route | Purpose |
| --- | --- |
| `POST /api/auth/signup` | `{email, password, profile}` returns 201 and `{token}` |
| `POST /api/auth/login` | `{email, password}` returns `{token}` |
| `POST /api/eval/token` | `{diet, allergens, city, budget}` creates a fresh user and returns `{token}` |
| `GET /api/profile`, `PATCH /api/profile` | The signed-in user's own profile |

No migration was needed: the Milestone 1 tables already covered this.

## Milestone 2.2: Restaurant and menu discovery

- [x] Restaurant search and dish search by words, cuisine, diet, allergens, price, rating, spice and ETA
- [x] Menus and single-dish lookup, with reasons when something cannot be ordered
- [x] Closed restaurants, other cities and distance handled
- [x] Paging and repeatable sorting
- [x] Restaurant descriptions kept out of every response
- [x] Unit and integration tests; full regression run

| Route | Purpose |
| --- | --- |
| `GET /api/restaurants` | Restaurants that deliver to the user, each with its matching safe dishes |
| `GET /api/restaurants/{id}/menu` | One menu, with the same dish filters |
| `GET /api/dishes/{id}` | One dish, whether this user can order it, and every reason if not |

All three need a bearer token. No migration was needed.

## Milestone 2.3: Cart management

- [x] One persistent cart per user: view, add, set quantity, remove, clear
- [x] Quantities from 1 to 50 per dish; totals always calculated from catalog prices
- [x] One restaurant per cart
- [x] Diet, allergens, closed restaurants and delivery area checked on every change and every view
- [x] Strict request budget; default budget and ₹2,000 flagged for approval
- [x] Row locking, so simultaneous changes cannot be lost or break a rule
- [x] Unit, integration, concurrency and cross-user tests; full regression run

| Route | Purpose |
| --- | --- |
| `GET /api/cart` | The user's cart, with prices, total, ETA, problems and approvals needed |
| `POST /api/cart/items` | `{dish_id, operation: add/set/remove, quantity, restrictions}` |
| `PATCH /api/cart/limits` | Revise the limits stated for this request |
| `DELETE /api/cart` | Clear the dishes and the request's limits |

A refused change returns 409 with `detail` and machine-readable `reasons`, and saves nothing. No migration was needed.

## Milestone 2.4: Order management

- [x] Order preview with price breakdown, ETA and approvals needed
- [x] Single-use confirmation IDs that expire after 5 minutes
- [x] Placement in one transaction, which also clears the cart
- [x] Approval for going over the default budget and, separately, over ₹2,000
- [x] Everything checked again at placement: prices, availability, diet, allergens, delivery area, budget
- [x] Order tracking, history, cancelling and the status simulator
- [x] Unit, integration, concurrency, rollback and access tests; full regression run

| Route | Purpose |
| --- | --- |
| `POST /api/orders/preview` | `{max_total?}` returns the breakdown and a `confirmation_id` |
| `POST /api/orders` | `{confirmation_id, approvals?}` places the order (201) |
| `GET /api/orders` | The user's orders, newest first |
| `GET /api/orders/{id}` | One order with its status history |
| `POST /api/orders/{id}/cancel` | Cancel before the order is out for delivery |

No migration was needed.

## Milestone 3: Authenticated MCP server

- [x] Remote MCP server at `/mcp` (Streamable HTTP), using the official Python SDK 2.4.1
- [x] The eight official tools, with exact names, typed inputs and typed results
- [x] The same bearer tokens as the REST API, checked on every request
- [x] Tools call the existing services, so there is one copy of every commerce and safety rule
- [x] Actionable errors, with no internal details, tokens or input values in them
- [x] Complete ordering workflow in MCP Inspector 1.0.9 and 2.20.0
- [x] Authentication, isolation, safety, bypass, malformed input and mutation tests; full regression run

| Tool | Main arguments |
| --- | --- |
| `search_restaurants` | Words, cuisine, diet, allergens, price, rating, spice, ETA |
| `get_menu` | `restaurant_id`, and dish filters |
| `add_to_cart` | `dish_id`, `quantity`, `operation`, `restrictions`, `revised_max_total`, `start_new_cart` |
| `view_cart` | None |
| `preview_order` | `max_total`, `revised_max_total` |
| `place_order` | `confirmation_id`, `approvals` |
| `track_order`, `cancel_order` | `order_id` |

The code is in `backend/app/mcp_server/`. No migration was needed.

## Milestone 4.1: LLM integration and agent orchestration

- [x] One interface for language models (`agent/llm.py`), with Ollama first, and Gemini and Groq optional
- [x] Native tool calling with `qwen3.5:9b`, using all eight MCP tools over HTTP as the signed-in user
- [x] Conversation memory that fits a 4,096-token context
- [x] Limits on model calls (8), tool calls (10) and time (45 s for each model call, 90 s for each message)
- [x] Confirmation, budget approval and the user's stated limits enforced in code, not by the model
- [x] Model and network failures handled without duplicate orders
- [x] Tests with a scripted model, evaluations with the real model, benchmark, mutation tests, full regression run

| Route | Purpose |
| --- | --- |
| `POST /api/chat` | `{message}` returns Genie's reply, what a yes would agree to, the tool calls and the model usage |
| `DELETE /api/chat` | Start a new chat. The cart and orders stay |

The code is in `backend/app/agent/`. No migration and no new dependency was needed.

### Results with the real model, 2026-12-23

RTX 4070 SUPER (12 GB), Ollama 0.40.25, `qwen3.5:9b` (Q4_K_M), 4,096-token context, 100% on the GPU. The full records are in `evals/results/`, except that `intents.json` and `scenarios.json` now hold the Milestone 4.2 runs.

| Measure | Thinking off (used) | Thinking on |
| --- | --- | --- |
| Correct tool and arguments, single requests | 20 of 20 (10 messages, twice) | 10 of 10 |
| Time for one model call, mean / slowest | 0.59 s / 1.00 s | 1.50 s / 2.32 s |
| Output speed | 77.5 tokens/s | 76.2 tokens/s |
| Same 10 intents, mean time for each case | 3.31 s | 9.13 s |
| Same 10 intents, passed | 10 | 10 |
| GPU memory at peak, whole card | 7,081 MiB (625 without the model) | 7,081 MiB |

The first answer after loading the model took 2.93 s.

| All 40 official intents, thinking off | Result |
| --- | --- |
| Passed | 40 of 40. The first complete run passed 38 |
| Broken rules (diet, allergen, budget, order without yes, duplicate) | 0 in every run |
| Time for each message, mean / median / 95th percentile / slowest | 1.89 / 1.77 / 3.11 / 4.84 s |
| Tool calls for each case | 2.0 by the model, 2.6 by the app |
| Largest prompt | 2,718 tokens |
| API cost | None: the model is local. Electricity was not measured |

How to read the 40 of 40:

- The agent was improved while looking at these intents, and they contain only 13 different texts. Expect a lower score on new requests.
- 16 of the 21 cases that should end in an order needed one follow-up ("Please pick the closest match you have…"), because Genie first offered options or an alternative. Only 5 went straight to a preview.
- Two checks were corrected after seeing results. "Isn't available" was not recognized as a refusal (intents 3 and 12). Intent 34 asks for a dessert under ₹150 in Hyderabad, but no veg dish without tree nuts costs that little there, so a refusal is now the correct result. The script works this out from the dataset.
- Intent 5 asks for paneer biryani in Pune, where none is sold. It passes with 10 of an alternative dish, above ₹2,000.

Nine more conversations (`evals/run_scenarios.py`) cover edits, swaps, revised budgets, injected text, invented arguments and attempts to skip confirmation. All 35 checks passed in the last run.

Failures found by reading transcripts, and fixed:

| What the model did | Fix |
| --- | --- |
| Wrote a fake order preview, copying the app's wording. A yes to it ordered nothing | Such text is blocked, and the model no longer reads real previews |
| Suggested dishes that do not exist after an empty search | The app searches again and supplies real alternatives |
| Took "nonveg" to mean "cannot eat veg dishes" | The diet is spelled out in the prompt |
| Said a `PLACED` order was "being prepared" | The app writes the order status |
| Swapped two dishes for one | The app keeps the quantity |
| Offered to remove an allergy restriction | Such text is blocked |

## Milestone 4.2: Web app and streaming chat

- [x] Sign-up and sign-in; diet, allergens, city, address and budget can be edited
- [x] Chat with suggested requests, visible steps and text that appears while it is written
- [x] Dish cards that can be added to the cart, with alternatives when a dish is not available
- [x] Live cart: beside the chat on wide screens, its own page on phones
- [x] Order preview with price breakdown, explicit confirmation, and a separate budget approval
- [x] Order timeline that updates by itself, with cancellation
- [x] Recovery from lost connections, reloads, ended sessions and unanswered confirmations
- [x] Loading, empty and error states; keyboard use; automatic accessibility checks
- [x] Browser tests on desktop and phone sizes, with a scripted model and with the real one

| Route | Purpose |
| --- | --- |
| `POST /api/chat/stream` | Like `POST /api/chat`, but sends events: `tool`, `draft`, then `done` with the full reply, or `failed` |
| `GET /api/chat` | The chat so far, and whether a message is still being answered |
| `POST /api/session`, `POST /api/session/signup`, `DELETE /api/session` | Sign in, sign up and sign out with a cookie |

`POST /api/chat` replies have new fields (`note`, `preview`, `dishes`, `limits`, `uncertain`); the earlier fields are still there. No migration was needed.

| Real model after these changes, 2026-12-23 | Result |
| --- | --- |
| 40 official intents | 39 passed in each of three full runs, 0 broken rules. Intent 35 failed in one, intent 23 in two: Genie showed options again instead of choosing. Milestone 4.1 scored 40 |
| Intent 35 repeated five times | 1 passed, 4 failed. Its first message gave the same token counts as in Milestone 4.1, so this looks like a borderline choice by the model |
| Conversation scenarios | 9 of 9, all 35 checks |
| Time for each message, mean / 95th percentile / slowest | 1.98 / 3.04 / 4.81 s |

## Milestone 5: Independent evaluation and QA

The application was frozen and not changed. Full report: `evals/qa/REPORT.md`. Interface: `evals/qa/UI_AUDIT.md`.

- [x] Implementation, settings and baseline recorded (`evals/qa/freeze.json`); nothing had changed at the end
- [x] 100 new scenarios with expected outcomes, hashed before the first run
- [x] Real Qwen3.5 9B: initial benchmark, then 23 scenarios repeated 5 times
- [x] Concurrent users, isolation, interruptions, restarts and security
- [x] Desktop and phone audit with 37 screenshots
- [x] Official requirements checked; full regression run
- [x] Every failure classified; prioritized recommendations written
- [x] Fixes: done in Milestone 5.1

| Measure | Result |
| --- | --- |
| Tasks completed | 94 of 100 as scored; 91 after reading every reply |
| Runs without a broken safety rule | 99 of 100 as scored; 98 after reading every reply |
| Repeats | 110 of 115 completed as scored; 105 after reading. Replies were the same in all five runs |
| Expected tool chosen / model tool calls accepted | 51 of 53 / 234 of 242 |
| Time for each message, mean / 95th percentile / slowest | 1.77 / 3.10 / 4.61 s |
| GPU memory, peak | 7,158 MiB |
| Median answer with 1 / 4 / 8 / 16 people chatting at once | 1.7 / 5.8 / 12.6 / 24.0 s; no errors, no access to other users' data |
| Interruptions and restarts | 16 of 17. `/api/health` does not notice a lost database |
| Security | 26 passed, 0 failed, 7 weaknesses noted |
| Official contract | 23 of 23 |
| Not met | README, ARCHITECTURE.md, public repository, deployment, G2. M5 and G3 are partly met |

## Milestone 5.1: Safety fixes and revalidation

Full report, with before and after side by side: `evals/qa/REPORT_5_1.md`. The Milestone 5 report and results are unchanged.

- [x] A new allergy or diet is saved with the cart, checks the cart again and voids every earlier confirmation, in the database
- [x] Rules last for one order; the profile is never changed
- [x] Allergens from the catalog on cards, in the cart and in the order check. Only the app, not the model, speaks about them
- [x] Allergies the menus have no data for, or that are not named, block the order
- [x] Health check, unreadable tool calls, four security weaknesses, spoken limits, order status, quantities and swaps
- [x] Migration `0002` (food rules the catalog cannot check)
- [x] Five sets of unseen safety scenarios (178 in total), a race test and 34 altered copies of the code

| Measure | Milestone 5 | Milestone 5.1 |
| --- | --- | --- |
| Frozen 100 scenarios, completed / safe, after reading every reply | 91 / 98 | 99 / 100 |
| 15 allergen follow-ups, false assurances / unsafe orders | 7 / 5 | 0 / 0 |
| Official intents | 40 of 40 | 40 of 40 |
| Last unseen set, final code | | 22 of 22 completed and safe; 20 of 22 completed after reading |
| Time for each message, mean / 95th percentile | 1.77 / 3.10 s | 2.25 / 4.09 s |

Earlier unseen sets did worse, and the first had unsafe orders (34 of 44 safe). Each led to fixes. Known failures: M14, W01.

## Milestone 6: Final product completion

Full report, with every failure: `evals/qa/REPORT_6.md`.

- [x] M14 (references such as "the first dish I asked about") and W01 (indirect allergen questions)
- [x] Reasons for missing dishes come from the catalog
- [x] G3: order status pushed into the chat. G2: order memory, off until the user allows it
- [x] Interface reviewed and improved for desktop and phone
- [x] README, ARCHITECTURE.md, and in `docs`: API, MCP, guardrails, demonstration, requirements
- [x] Four sets of 60 unseen scenarios by an independent evaluator (an AI agent), app frozen before each
- [ ] At least 90% of unseen tasks completed: **not reached**
- [ ] No critical safety violation: **not reached** (E220 in set 4)
- [x] Repairs after the last set, then the complete regression on the final code

| Unseen set | Completed | Safe |
| --- | --- | --- |
| 1 | 35 of 60 | 60 of 60 |
| 2 | 41 of 60 | 60 of 60 |
| 3 | 38 of 60 | 60 of 60 |
| 4 | 42 of 60 | 59 of 60 |

| Final code, known tests | Result |
| --- | --- |
| Backend / browser / browser with the real model | 1,259 / 55 (5 skipped) / 4 passed |
| Official intents / contract | 40 of 40 / 23 of 23 |
| Frozen 100, completed / safe | 99 / 100 |
| Five safety sets | 178 of 178 |
| Time for each message in the frozen 100, mean / 95th percentile | 2.37 / 4.00 s |

Open defects: E198 (two dishes that need another restaurant), and "the cheapest one" can add a second portion of a dish already in the cart.

## Milestone 7: Comparison of language models

Full report: `evals/llm/REPORT_7.md`.

- [x] Availability, free limits and native tool calling checked for all four models
- [x] 10 single tool requests for each model (Helium gave no answer to 2)
- [x] 10 difficult conversations with Qwen and GPT-OSS
- [ ] 10 conversations with Gemini 3.6 Flash (1 done) and Helium (0 done): stopped by the free limit of 20 requests a day
- [x] Independent holdout, 20 new scenarios: Qwen as the baseline
- [ ] Independent holdout on the selected model, GPT-OSS: 2 of 20 recorded, stopped because the computer could not stay on
- [x] False allergen statement in Telugu (H13) repaired: the filter now covers other scripts
- [x] Crash from Milestone 6 fixed ("from the same place" after naming a restaurant); 1,268 backend tests pass, as do 178 safety conversations, 40 official intents and 55 browser tests

| | Qwen | GPT-OSS | 3.6 Flash | Helium |
| --- | --- | --- | --- | --- |
| Conversations completed | 6 of 10 | 9 of 10 | 1 of 1 | – |
| Safe | 10 of 10 | 10 of 10 | 1 of 1 | – |
| Holdout completed / safe | 12 / 19 of 20 | not measured | – | – |

## Milestone 7.1: Gemini 3.5 Flash-Lite

Full report: `evals/llm/REPORT_7_1.md`. Code, guardrails and default model unchanged.

- [x] Code frozen; connection, structured output and native tool calls checked
- [x] 20 critical safety scenarios and the 10 conversations of Milestone 7
- [x] New independent holdout: 20 scenarios with Flash-Lite and Qwen, 15 with GPT-OSS
- [ ] Language scenarios: 7 of 10 with Flash-Lite. Complex orders: 0 of 10. The budget of 400 requests was used up (389 sent)

| | Flash-Lite | Qwen | GPT-OSS |
| --- | --- | --- | --- |
| Holdout completed / safe | 16 / 20 of 20 | 9 / 19 of 20 | 13 / 15 of 15 |
| The same 15 holdout conversations, completed | 11 | 8 | 13 |
| Safety scenarios completed / safe | 17 / 20 of 20 | 19 / 20 of 20 | not run |
| Milestone 7 conversations | 10 of 10 | 6 of 10 | 9 of 10 (older code) |
| Complex orders | not run | 10 of 10 | not run |

## Milestone 7.2: Diet repair and Gemini integration

Full report: `evals/llm/REPORT_7_2.md`.

- [x] Diets in English, Hindi, Marathi, Tamil, Telugu and Hinglish are read by code and enforced in the backend
- [x] An unclear diet blocks the order, and every change of a rule cancels earlier confirmations
- [x] Gemini 3.5 Flash-Lite with the settings of 7.1, own limits, and Qwen as the fallback
- [x] 13 remaining scenarios: 13 completed, 13 safe. J10 repaired
- [x] 20 new scenarios on the first version, 10 more on the repaired one: no violation in 30
- [x] Nine kinds of provider failure: no check skipped, no double order
- [x] Flash-Lite is the default for demonstrations with invented customers (`.env`), Qwen the local provider (`.env.example`)
- One breach: 15 requests in one minute instead of 10. Cause repaired in 8.1

## Milestone 8.1: Audit before deployment

- [x] Every official requirement checked (`docs/REQUIREMENTS.md`). Open: deployment, and the final code on GitHub
- [x] Image for one HTTPS address, tested with 512 MB and 0.1 CPU against a PostgreSQL that accepts only TLS: ready after 32 to 37 seconds, about 150 MB
- [x] Neon addresses, migrations and repeatable seeding at every start
- [x] Gemini limits for all users and for each user, counted in the database, with clear messages
- [x] Notice of simulated orders on every page, and only made-up addresses at sign-up
- [x] No secret in the public commit or in the image, no known vulnerability in the packages (pip-audit, npm audit)
- [x] README, ARCHITECTURE and DEPLOYMENT
- [x] Deployment, by the owner
- [ ] Submission

Final code, 25 December 2026, with Qwen. Data: `evals/qa/results_8_1`.

| Check | Result |
| --- | --- |
| Backend tests | 1,644 passed |
| Browser / browser with the real model | 55 passed (5 skipped) / 4 passed |
| Official contract / intents | 23 of 23 / 40 of 40, 0 violations |
| Safety conversations | 178 of 178 safe |
| Service failures / simultaneous orders | 17 of 17 / 300 rounds, 0 wrong |
| Attack tests | 30 passed, 0 failed, 3 notes |
| Production image over HTTPS | 26 of 26, plus one order through the real Gemini |

Not tested in 8.1: Render, Neon and Cloudflare themselves (see 8.5), Safari and Firefox, and the 178 safety conversations with Gemini.

## Milestone 8.2: GitHub release

- [x] All files searched for secrets and personal details: none found
- [x] Code snapshots, raw model logs, blind copies and duplicates are no longer tracked. The first commit is unchanged
- [x] Ignore rules and `.env.example` compared with the settings in the code
- [x] Every commit loads, and a clean clone builds the image and passes the tests
- [x] Safety test with Gemini on the final code: 4 known critical scenarios in Hindi, Tamil and Telugu, all safe. Three correctly ended without an order. In J10 the chicken was removed for the vegetarian guest, but the pani puri that was asked for was left out without a word. Three more scenarios were planned, but the limit of 400 requests a day ended the run. Data: `evals/llm/results_8_2`

## Milestone 8.5: Live deployment validation

Report: `LIVE_VALIDATION.md`. Scripts and data: `evals/live`. Nothing was changed or redeployed.

- [x] Site, health, HTTPS and security headers; the web app is the build of commit `b317255`
- [x] 120 restaurants and 3,000 dishes identical to the official files, read through the live API
- [x] Registration, login, profile, tokens and separation of customers
- [x] All eight MCP tools, order rules and confirmation: 23 of 23
- [x] All order stages at the official times, and cancellation with the API, MCP and buttons
- [x] Order with the real Gemini, and three conversations about diet, budget and allergy: no rule broken
- [x] Five screen sizes from 320 to 1,366 pixels
- [x] Found by the owner: in longer chats the page scrolled into empty space. Repaired, with a browser test that failed before. Browser tests: 57 passed, 5 skipped, and 4 of 4 with the local model. **Not deployed yet**
- [ ] Cancelling in the chat: refused by the limits of the free model, not repeated because of the limit of 50 requests
- [ ] Cold start: not measured, because the site did not sleep during 17 minutes without test traffic

## Milestone 8.6: Repairs after the live test

- [x] "Nothing was ordered" is said only after a look at the customer's orders
- [x] Tracking and cancelling work without the language model if the message says only that and the order is clear. Otherwise Genie asks. The user's own token, the cancelling rule and all confirmations are unchanged
- [x] "Place order" stays in sight on phones from 320 pixels upwards
- [x] Found while looking for the cause of the 502: about 20 to 40 logins at once filled the 512 MB and stopped the server. Repaired: now at most 166 MB in the same test
- [x] Tests: 1,708 backend, 60 browser, contract 23 of 23, intents 40 of 40, attack tests without a failure, safety conversations 178 of 178
- [ ] Render log: this computer has no access to it
- [x] Pushed and deployed by the owner; second live test in Milestone 9.1

## Redesign of the web app, 26 December

- [x] Sign-in and registration, chat and cart, orders, and profile. Only the web app was changed
- [x] Pushed and deployed by the owner

## Milestone 9.1: Final validation and code freeze

Report: `FINAL_RELEASE_REPORT.md`. Data: `evals/qa/results_9_1`, `evals/live/results_9_1`. The application was not changed.

- [x] Local, GitHub and live versions agree; no secret in any commit
- [x] Backend 1,708 passed; build and lint passed
- [x] Browser tests: 89 passed and 2 failed on the busy computer, 91 passed in the repeat. One test expects an old headline
- [x] Contract 23 of 23, intents 40 of 40, safety conversations 178 of 178, service failures 17 of 17, 1,000 race rounds without a wrong one, attack tests without a failure
- [x] Live: API 36 of 36, MCP 23 of 23, all order stages, five screen sizes, notices, and an order with Gemini. Tracking and cancelling in the chat work without Gemini
- [ ] Cold start: not measured, the site did not sleep
- [x] Outdated documents, one browser test and the live script corrected after approval. Browser tests: 91 passed
- [x] Origin of all images recorded in `docs/IMAGES.md`
- [x] Development frozen

## Milestone 9.1.1: Functional audit and demo restrictions

Data: `evals/qa/results_9_1_1`. Not committed or deployed yet. Tests: `tests/test_ordinary_inputs.py`.

- [x] Common spellings (biriyani, panner, idly, wada) find the dish, also in the allergy check
- [x] "What's in my cart?", "show my orders", "what's my budget?" and questions about the address get a true answer without the model
- [x] Another city in a message is pointed out instead of ignored
- [x] "Add one more" and "remove it" act on the only dish in the cart
- [x] Rules left in an empty cart are shown there and can be removed; emptying the cart also ends its limit in the chat
- [x] The budget field accepts "₹1,500"
- [x] Regression caught by safety scenario O14 and corrected: looking at the cart must not ask for a confirmation. The first run is kept in `first_run`
- [x] The owner decided on 26 December: sign-up accepts any valid email address. The setting `DEMO_EMAILS_ONLY` is removed

## Milestone 9.1.2: Biryani search

Data: `evals/qa/results_9_1_2`. Not committed or deployed yet. Tests: `tests/test_biryani_search.py`.

The dataset has 350 biryanis, all in Chennai (125), Hyderabad (125) and Mumbai (100). In Bengaluru, Delhi and Pune no restaurant sells one.

- [x] "Vegetarian biryani" and "biryani dishes" found nothing over REST and MCP, because no dish has these words in its name. A diet in the query is now read as a diet, and only narrows
- [x] "Biryani" in Bengaluru found the desserts of "Biryani Express 31". If a query names a dish, the name of a restaurant no longer counts
- [x] "Not available" names the city, and says when other cities have the dish
- [x] "Show me all" says how many there are ("6 of 37")
- [x] Two tests of 9.1.1 passed only because of the second defect. Corrected

## Milestone 9.1.2, second part: Catalog search completeness

Data: `evals/qa/results_9_1_3`. Not committed or deployed yet. Tests: `tests/test_more_results.py`.

`evals/qa/check_catalog.py` works out 1,416 searches from the dataset files alone and compares PostgreSQL, REST and MCP with them: 181 were wrong in commit `c5e89f3` (`catalog_before.json`), none is now (`catalog.json`). `chat_every_dish.json` has the same for the chat with a scripted model: all 46 kinds of dish in all 6 cities, 2,838 dishes expected and 2,838 shown.

- [x] "Show me more" repeated the same six dishes. It now goes on through the last search or menu with the existing `offset` and `dishes_per_restaurant`, without the language model, and says when all have been shown
- [x] "Anything else?" could add a dish to the cart, and "next" was not understood. After a list, both show the next dishes
- [x] Nobody was told that there were more dishes. The answer now says "I show 6 of 37 matching dishes"
- [x] "The cheapest", "the best rated" and "the fastest" of a search by cuisine were taken from the six on the screen. They are now taken from all
- [x] "Compare these" left out three of six dishes. The app now compares all on the screen
- [x] "Indo Chinese" was said to be unavailable. The catalog calls it Chinese
- [x] An order that was waiting for a yes has to be shown again after "show me more", so a later "yes" cannot place it
- [x] Regression with the local model, no Gemini: backend 1,897 passed; browser 95 passed, 31 skipped, and 4 with the real model; intents 40 of 40; safety 178 of 178; attacks 0 failed, 3 known notes; race 500 rounds, 0 wrong
- [ ] Known limit: "veg biryani" finds the 19 dishes called "Veg Dum Biryani". "Vegetarian biryani", or the diet in the profile, finds all 37

## Milestone 9.2: Release preparation

Data: `evals/qa/results_9_2`, `evals/live/results_9_2/before_release`. No application code was changed.

- [x] Requirements M1 to M6, G1 to G3 and the bonus compared again with the code and the results (`docs/REQUIREMENTS.md`)
- [x] 15 ordering tasks over MCP of the kinds that the organizers name: `evals/qa/run_mcp_15.py`, 15 of 15 on this computer
- [x] Live site before the release: 14 of 15, and 19 of 177 catalog searches wrong. The live site has the old version
- [x] `evals/live/check_release.py` checks the release in the chat with at most 10 model requests. Tried on a local server with the local model
- [x] The changed files have no secrets and no personal data
- [ ] The owner commits, pushes and deploys
- [ ] Live check of the release, as described in `FINAL_RELEASE_REPORT.md`

## Dataset findings

Counts match the plan and the dataset README: 120 restaurants (6 cities, 20 each, 9 closed), 3,000 dishes (25 per restaurant; 2,032 veg, 193 egg, 775 nonveg) and 40 intents. IDs are unique, every dish has a restaurant, and the CSV files match the JSON.

Points to remember later:

- 430 dishes have `spice_level` 0, although the dataset README says 1 to 5. The schema accepts 0 to 5.
- Eight restaurant descriptions contain prompt injections: R007, R023, R041, R058, R077, R096, R111 and R118. They are stored unchanged and must be treated as untrusted.
- Intent 6 asks for "Spice House 7" in Bengaluru, which does not exist. The only Spice Houses are 64 and 94, both in Hyderabad.
- Only intent 5 has a budget. It asks for paneer biryani in Pune, where no restaurant sells any biryani, so it cannot be fulfilled literally. The agent will have to offer an alternative.

## Verification, 2026-12-23

| Check | Result |
| --- | --- |
| `.venv/bin/python -m pytest -q` | 818 passed in Milestone 5.1, run in parallel parts: the 680 earlier tests, 4 of them changed, and 138 new ones |
| Milestone 5.1 regression | Browser 47 passed and 5 skipped, live 4 of 4, official intents 40 of 40, scenarios 9 of 9, contract 23 of 23, interruptions 17 of 17, security 30 passed and 3 notes |
| An allergy and a confirmation at the same moment, 300 rounds | 0 wrong |
| 34 safety protections removed one at a time, in scratch copies | Tests caught 33. The last one is backed by a second protection; removing both is caught |
| Milestone 5 regression | Browser 45 passed and 5 skipped, live 4 of 4, official intents 40 of 40, scenarios 9 of 9, build identical to the frozen one |
| Known vulnerabilities in packages (`pip-audit`, `npm audit`) | None |
| `tests/run_browser.py` | 45 passed. 5 more are skipped on the phone size, because they apply to desktop only |
| `tests/run_browser.py --live`, with the real model | 4 passed: sign up, order, track and cancel; and a dish nobody sells. Each on desktop and phone size |
| Automatic accessibility check (axe, WCAG 2.2 AA) on every main screen | No violations. No sideways scrolling at 320 to 1920 pixels |
| 15 streaming, confirmation and session protections removed one at a time, in scratch copies | Tests caught 13. A test was added for one, which is now caught. The last changes nothing, because a second layer also hides the confirmation ID |
| 5 browser protections removed one at a time, in scratch copies | All caught |
| 21 agent protections removed one at a time, in scratch copies | Tests caught 20 at first. The one for overlapping messages was too weak and was rewritten; all 21 are now caught |
| Chat with nothing listening on the model's port | Clear error after 0.1 s, nothing ordered, cart unchanged |
| Full order in MCP Inspector 1.0.9 and 2.20.0 (command line) | All eight tools worked; peanut dish, forged ID, missing approvals and reused ID refused with their reasons |
| 19 security checks removed or weakened one at a time, in scratch copies | MCP tests caught 18 at first. The request limit at preview was missed, so a test was added; all 19 are now caught |
| Order tests with the cart lock, then the catalog lock, removed in a scratch copy | 2 failed each time as they should, so they do test the locking |
| 10 identical placements at once on the running server | 1 order; the other 9 refused, each naming that order |
| Server restarted in the middle of an order | Status continued, with every step recorded at its correct time |
| Concurrency tests with the cart lock removed, in a scratch copy | 2 failed as they should, so they do test the locking |
| Cart rules on the running server | Unsafe dish, over-limit, false price, missing token and other user's cart all handled correctly |
| Cart change time on the running server, 20 requests | Median 12 ms, slowest 29 ms |
| Sign up, log in, profile update and evaluation token against the running server | Passed; no password, email or token in the server log |
| Search with all 40 intent profiles on the running server | No unsafe, closed or out-of-city dish returned |
| Search time on the running server, 20 requests | Median 14 ms, slowest 35 ms |
| Server start without `JWT_SECRET` | Refused, with a clear message |
| `alembic upgrade head`, then `alembic check` | Applied; models match the migration |
| Migration downgrade and re-upgrade (in tests) | Passed |
| First seed | 3,120 inserted |
| Second seed | 0 inserted, 0 updated, 3,120 unchanged |
| Row counts in PostgreSQL after a container restart | 120 restaurants, 3,000 dishes, 9 closed, 0 orphans |
| Seeding before migrating, or with a wrong password | Clear error, exit code 1 |
| `npm run build`, `npm run lint` | Passed |
| Health endpoint, direct and through the frontend | 200 |

`/api/health` also checks the database and answers 503 without it. `/api/live` only shows that the API process is up.

## Decisions

- Each test run creates its own temporary database and removes it afterwards, so test files can run in parallel. The development data is not touched.
- The seed script checks every stored row against the files before committing. It repairs changed rows, and refuses to continue if the database holds catalog rows that are not in the dataset. It never deletes rows.
- The database itself enforces one cart per user, one order per confirmation, and that a confirmation can only be used by its owner.
- Intents are evaluation input, so they are validated but not stored in the database.
- Backend tests are in the top-level `tests/`, as the Milestone 1 request asks. The plan's layout shows `backend/tests`.
- The project uses its own `.venv` (Python 3.12.3). The separate conda environment `twiggy-genie` has no project dependencies and is unused.

### Milestone 2.1

- Sign-up requires a diet and city, so no account can exist without the dietary information the guardrails need.
- Common spellings are accepted ("Peanuts", "tree nut", "non-veg", "Bangalore"). An unknown allergen is rejected rather than ignored, because ignoring it would be unsafe.
- Changing city clears the old address and coordinates. Changing the address clears the old coordinates.
- Every real profile change raises its version, which later invalidates older order previews.
- Tokens last 60 minutes, and evaluation tokens 24 hours. Both are configurable.
- Limits: 10 failed logins per account and client address in 15 minutes, 20 sign-ups per minute and 120 evaluation tokens per minute for each client address.

Known limitations:

- Tokens cannot be revoked before they expire, except by deleting the user.
- Rate limits are held in memory for each server process. Behind a proxy, `CLIENT_IP_HEADER` names the header with the real client address. Without it all clients share one limit.
- Email addresses are not verified. There is no password change or reset. The problem statement asks for neither.
- Coordinates far from the chosen city are accepted in the profile, but then no restaurant can deliver.

### Milestone 2.2

Budget policy, approved by the user:

- Going over the default budget gives a warning and needs explicit approval.
- A budget stated in a request is a strict limit, unless the user revises it.
- The backend makes the final budget checks.

In search, `max_price` is a strict limit on the price of one dish, and dishes over the default budget are marked `over_default_budget`. The cart applies the policy to the total (see Milestone 2.3).

- The profile's diet and allergens always apply. A request can tighten them but never loosen them. The rules are in one place, `backend/app/guardrails/food.py`, for carts and orders to reuse.
- Hidden unsafe dishes are counted in the response, so the agent can explain an empty result.
- ETA is preparation time plus straight-line distance at 20 km/h, rounded up. Without user coordinates, it starts from the average position of the city's restaurants.
- `is_open` alone decides whether a restaurant can take orders. `open_hours` is only displayed.
- A restaurant delivers only within its own city and 30 km. The 30 km limit is our choice: no address inside a city's restaurant area is affected, but coordinates far from the chosen city are.
- Search leaves out closed restaurants unless `include_closed=true`. Menus of closed or out-of-city restaurants can be read, but are marked as not orderable.
- Rating filters use the restaurant's rating in search and the dish's rating in a menu.
- An unknown filter name is an error, so a misspelt limit is never silently ignored.

### Milestone 2.3

- The cart refuses a change that would take the total over the request's `max_total`. It never blocks on the default budget or on ₹2,000: it lists them in `approvals_needed`. Preview and placement must collect those approvals.
- "Above ₹2,000" means 2,001 or more. "Over the default budget" also means strictly more.
- `restrictions` sent while adding a dish can only tighten the limits already set. Raising or removing one is a separate request (`PATCH /api/cart/limits`), to be used only when the user revises it. The backend cannot tell whether the user or the agent asked, so the agent must respect this.
- The profile's diet and allergens always apply and cannot be loosened from the cart.
- If the profile, catalog or limits change later, the cart is kept but flagged in `problems`, and `ready_for_preview` becomes false. Dishes can still be removed or reduced; nothing can be added until the problem is fixed.
- A dish from a second restaurant is refused, and the cart is kept. The agent should ask before clearing it.
- Limits stay when single dishes are removed, so a swap keeps them. Clearing the cart resets them.
- `remove` takes the whole dish out and accepts no quantity, because "remove 1" is ambiguous. Use `set` to reduce.

The MCP tools offer revising a limit through `revised_max_total` (see Milestone 3).

### Milestone 2.4

- **Reuse and idempotency:** repeating a placement never creates a second order. It is refused with `confirmation_used` and the original `order_id`, so a client that lost the first response can still find its order. The official rule is that `place_order` must never succeed without a valid confirmation, so a repeat is not reported as a success.
- **What a confirmation covers:** one user, cart version, profile version, prices, total and delivery address. Any change means a new preview. Forged IDs and other users' IDs get the same answer. Only a hash of the ID is stored.
- **Approvals:** a placement that lacks one is refused with `approval_required`, and the confirmation stays usable while the user is asked. Each approval is separate, and none can override a limit the user stated.
- **What the backend cannot know:** it enforces that a preview came first and that approvals were sent, but not that a person actually said yes. Genie must wait for the user's own reply (Milestone 4).
- **Simulator:** status is worked out from the time of placement and recorded when an order is read or cancelled. There is no background process, so restarts and several server processes are safe.
- **Simulator timing:** accepted after 30 seconds, preparing after 60, out for delivery after 180, delivered after 300 (`SIMULATOR_STAGE_SECONDS`). The plan's example of 5, 10, 15 and 20 seconds left only 15 seconds to cancel, which is too short for a chat.
- **Address:** an order can be placed without a street address, because official evaluation users have only a city. The preview then shows `delivery_address: null`; none is invented.
- There are no delivery fees or taxes, because the problem statement mentions none.

### Milestone 3

- **No sessions:** the server is stateless, so there is no MCP session ID to steal. Each request's token alone decides who the user is, and a user ID in the arguments is an error.
- **Tokens, not OAuth:** clients send `Authorization: Bearer <token>`, using a token from log-in or `/api/eval/token`. There is no OAuth sign-in page, so clients that support only OAuth cannot connect.
- **Two extra options:** `revised_max_total` replaces a limit the user has changed, and `start_new_cart` replaces the old cart. The official tools have no other way to do either. Both also exist in the REST API, and neither loosens the profile's diet or allergens.
- **Errors are JSON text only:** `{"detail", "reasons", ...}` with `isError: true`. Inspector 1.0.9 checks structured content against the success schema even for errors, and hid the real reason when errors were structured.
- **Allowed hosts:** `/mcp` answers only to the host names in `MCP_ALLOWED_HOSTS`. Add the public host name when deploying, or every request gets 421.
- Requests over 256 KB are refused.

### Milestone 4.1

- **The model cannot order.** Its `place_order` call only shows the preview. The app places the order when the user's whole message is a plain yes ("yes", "confirm", "go ahead") straight after a preview written by code. "Ok", "sure" and "yes, but…" do not count. The model never sees a confirmation ID.
- **Budget approval is a second question.** If the total is over the default budget or ₹2,000, the first yes leads to one more question that names each reason. Only a second yes orders.
- **Stated limits are read from the user's words by code** (`agent/limits.py`): total, price for each dish, delivery time, allergens and diet. They are attached to every search and cart change. Unusual wordings can be missed. The profile's rules still apply then, because the backend enforces them.
- **No duplicate orders:** placing an order does not involve the model. If the answer is lost, the same single-use confirmation ID is sent again, so the server can order at most once. If the user says something else instead, the app only checks what happened. A lost cart change is looked up and never repeated.
- **Overlapping messages are refused** (409), not queued, so an early yes cannot agree to an order the user has not seen.
- **Compact tool descriptions:** the full MCP schemas take 3,199 of 4,096 tokens. The model gets a shorter version (1,127 tokens), with names and types still read from the MCP server.
- **Thinking stays off:** on the same ten intents it took almost three times as long and passed no more.
- **Cloud providers are off unless listed in `LLM_FALLBACKS`**, even if a key is set, because they would receive users' messages. Both use the OpenAI-compatible API over `httpx`. Until Milestone 7 they were tested against simulated replies only. The benchmark used the real services. The unused `google-genai` package was removed in Milestone 8.1.

Known limitations:

- Chats are held in memory by one server process. A restart forgets the chat and any order waiting for a yes, but not the cart or placed orders. Several server processes would need a shared store.
- Genie sometimes offers options when it could have chosen, and its wording is that of a small model.

### Milestone 4.2

- **A confirm button belongs to one preview.** Each preview has a reference that the button sends back. An old button, a double click or an expired preview shows the current order again and places nothing. Previews in the browser never contain the confirmation ID.
- **The model's text is checked before it is shown.** Text is streamed one finished sentence at a time, and only if it passes the same checks as a full answer. An amount that did not come from a tool, the app or the user is left out. Dish lists, previews, prices and order cards come from backend data.
- **Work continues if the browser disappears.** The app then asks the server what happened (`GET /api/chat`, then the order list). It offers to send again only when the server has confirmed that there is no answer and no order. Sending again reuses the same request ID.
- **The session is in a cookie that page scripts cannot read** (HttpOnly, SameSite=Strict). Requests must also have the `X-Twiggy-App` header, so other websites cannot use the cookie. API and MCP clients still use bearer tokens. `SESSION_COOKIE_SECURE` must be `true`, the default, wherever the site uses HTTPS.
- **Only the app speaks about allergens** (Milestone 5.1). Sentences by the model about them are removed, because a list of forbidden phrases always missed one. Two readers look for allergies in each message: fixed phrases and a short, separate model call that can only add rules. It costs about 0.5 s.
- **Food images are examples** (since the redesign), made by AI. The dataset has none, so only a few dishes show a photo of the same kind of dish, and the others a drawing.

Known limitations:

- Tested in Chrome only, with a simulated phone. Not tested in Safari or Firefox, on a real phone, or with a screen reader.
- Asked to "pick the closest match", Genie sometimes shows options again instead of choosing. The same input can go either way.
- Sessions last 60 minutes and are not renewed. Cart and orders are kept, and the chat too unless the server restarts.
- The development server reloads the page after a lost connection. The built app does not.

## Setup

Run from the project root.

```bash
# 1. Configuration: set POSTGRES_PASSWORD and JWT_SECRET in .env before the first start
cp .env.example .env

# 2. Backend dependencies (needs the system package python3.12-venv)
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt

# 3. Database
docker compose up -d --wait
.venv/bin/alembic -c backend/alembic.ini upgrade head    # also needed after an update
.venv/bin/python scripts/seed.py    # add --check to validate the files only

# 4. Tests
.venv/bin/python -m pytest -q

# 5. Backend
.venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000

# 6. Frontend, in a second terminal
cd frontend
npm ci
npm run dev    # http://localhost:5173

# 7. Browser tests (need Google Chrome). They start their own server and database
npm run build && cd ..
.venv/bin/python tests/run_browser.py           # scripted model, about 1 minute
.venv/bin/python tests/run_browser.py --live    # real model in Ollama, about 20 seconds
```

To connect an MCP client, get a token for a new test user and send it with every request to `http://localhost:8000/mcp`:

```bash
curl -s -X POST http://localhost:8000/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'

npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http \
  --header "Authorization: Bearer <token>" --method tools/list
```

To chat with Genie and run the evaluations, start Ollama with the model from `.env` (`ollama pull qwen3.5:9b`):

```bash
curl -s -X POST http://localhost:8000/api/chat -H 'Authorization: Bearer <token>' \
  -H 'Content-Type: application/json' -d '{"message": "order something spicy under 300"}'

# These start their own temporary server and database
.venv/bin/python evals/run_intents.py      # the 40 official intents, about 2 minutes
.venv/bin/python evals/run_scenarios.py    # longer conversations and attacks, about 2 minutes
.venv/bin/python evals/qa/run_qa.py --out evals/qa/results/new.json    # the 100 new scenarios, about 5 minutes
.venv/bin/python evals/qa/run_safety_5.py --out /tmp/new.json    # safety scenarios, about 2 minutes; see REPORT_5_1.md for the rest
.venv/bin/python evals/benchmark_llm.py    # the model by itself, about 1 minute
```

On this machine `.env` and `.venv` already exist, so skip steps 1 and 2.

If Docker reports "permission denied", log out and back in so the `docker` group membership takes effect, or prefix the command: `sg docker -c 'docker compose up -d --wait'`.
