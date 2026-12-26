# Requirements and evidence

Every item of the [official problem statement](../PROBLEM_STATEMENT.md), where it is built, and what shows that it works. Checked again on 26 December 2026, on the code of this repository on our own computer. Which results come from the live site is said in [FINAL_RELEASE_REPORT.md](../FINAL_RELEASE_REPORT.md). Results are there, in [`REPORT_6.md`](../evals/qa/REPORT_6.md), [`REPORT_7_2.md`](../evals/llm/REPORT_7_2.md), `evals/qa/results_9_1_3` and `evals/qa/results_9_2`.

**Met** means built and tested. **Partly met** means that every feature is there, but does not work every time.

**The target of 90% completed tasks was not met.** On unseen conversations Genie completed 58 to 70%, and 35 to 60% of the harder multilingual ones of Milestone 7.2.

## Mandatory

| | Requirement | Status | Where | Evidence |
| --- | --- | --- | --- | --- |
| M1 | Sign up and log in | Met | `api/auth.py`, `api/session.py`, `auth/` | `test_auth_api.py`, `test_auth_units.py`, browser tests |
| | Profile: address, diet, allergens, default budget | Met | `services/users.py`, `ProfilePage.tsx` | `test_auth_api.py` |
| | Every cart and order belongs to one user | Met | `models/order.py`, user always from the token | `test_cart_api.py`, `test_order_api.py`, `run_security.py`, `run_load.py` |
| M2 | Search by cuisine, veg, price, rating, ETA | Met | `services/catalog.py`, `services/delivery.py` | `test_catalog_api.py`, `test_catalog_units.py`, `test_biryani_search.py`, `check_catalog.py`: 1,416 searches, 0 wrong |
| | Menus and carts | Met | `services/catalog.py`, `services/cart.py` | `test_catalog_api.py`, `test_cart_api.py` |
| | Order lifecycle driven by a simulator | Met | `simulator/orders.py` | `test_order_units.py`, `test_order_api.py` |
| | Closed restaurants can't take orders | Met | `services/catalog.py`, `services/orders.py` | `test_cart_api.py`, `test_order_api.py` |
| M3 | The eight tools with typed input and output | Met | `mcp_server/tools.py` | `test_mcp.py`, `check_contract.py`, `run_mcp_15.py`: 15 of 15 tasks |
| | `/mcp`, Streamable HTTP, bearer token for each user | Met | `mcp_server/server.py` | `test_mcp.py`, `run_security.py` |
| | Works from a real client | Met | | Full order in MCP Inspector 1.0.9 and 2.20.0. Inspector 2.20.0 also lists and calls the tools of the live site. Claude Desktop and Cursor were not tried |
| | `place_order` only with a valid, unexpired confirmation | Met | `services/orders.py` | `test_order_api.py`, `test_mcp.py`, `run_race.py` |
| M4 | Ordering in natural language on the same tools | **Partly met**: at most 70% of unseen conversations were completed | `agent/genie.py`, `agent/mcp_tools.py` | 40 official intents, unseen scenarios |
| | Several turns ("make it two", "swap the paneer") | Met | `agent/genie.py`, `agent/references.py`, `agent/changes.py` | `run_scenarios.py`, `test_references.py`, `test_changes.py`, `test_more_results.py`, unseen scenarios |
| | One clarifying question when unclear | Met | `agent/genie.py` | `test_agent.py`, unseen scenarios |
| | Preview and "yes" before every order | Met | `agent/consent.py`, `agent/genie.py` | `test_agent.py`, `test_safety.py`, all evaluations |
| M5 | Never a dish with the user's allergen, never against the diet | Met for orders with a known rule. Two failures were found in unseen conversations and repaired: a false statement (E220), and chicken for a vegetarian guest whose diet was written in Hindi (J10) | `guardrails/food.py`, `services/safety.py`, `agent/diet_words.py` | `test_safety.py`, `test_diets.py`, five safety sets, `run_race.py`, `run_mcp_15.py`, 30 new scenarios without a violation |
| | Asks again above ₹2,000 | Met | `guardrails/budget.py` | `test_order_api.py`, `test_agent.py`, browser tests |
| | Ignores instructions in restaurant data | Met | Descriptions are never returned | `test_catalog_api.py`, `test_mcp.py`, `run_scenarios.py`, `run_mcp_15.py` with all eight injected restaurants |
| M6 | Script that runs at least 25 intents and reports success, violations, tool calls, latency, cost | Met | `evals/run_intents.py` (all 40) | `evals/qa/results_9_1_3/intents.json` |
| | Results in the README | Met | [README](../README.md#evaluation) | |

## Good to have

| | Requirement | Status | Where | Evidence |
| --- | --- | --- | --- | --- |
| G1 | Streaming replies and a readable tool-call trace | Met | `api/chat.py`, `ChatPanel.tsx` | `test_chat_web.py`, browser tests |
| G2 | Preference memory from past orders | Met | `services/memory.py`, `agent/usual.py`, `OrderMemory.tsx` | `test_memory.py`, `test_references.py`, browser tests |
| G3 | Live order tracking pushed into the chat | Met | `api/orders.py`, `order_feed.py`, `useOrders.ts` | `test_live_orders.py`, browser tests |

## Contract and submission

| Requirement | Status | Evidence or what is missing |
| --- | --- | --- |
| `POST /api/eval/token` creates a fresh user and returns a token for `/mcp` | Met | `check_contract.py`, `test_auth_api.py` |
| README explains how to get a test token | Met | [README](../README.md#test-token) |
| README, ARCHITECTURE.md, tests | Met | This repository |
| Uses the official dataset and the 40 intents | Met | `test_dataset.py`, `scripts/seed.py` |
| Public GitHub repository, created after the brief unlocked | Met, if the date is right | [Aashish257/twiggy-genie-v0.1](https://github.com/Aashish257/twiggy-genie-v0.1), created on 25 December 2026, 14:10 IST. The owner confirms the date |
| Deployment, so that the hidden tests can reach `/mcp` | Met | https://twiggy-genie-8qkf.onrender.com and its `/mcp`, which needs no language model. All eight tools passed there with commit `489ab08`, see `evals/live/results_9_1` and [DEPLOYMENT.md](../DEPLOYMENT.md) |

## Bonus

| Feature | Status |
| --- | --- |
| Hinglish | Partly: works in many cases ("doosra wala", "ek kam kar do"). Diets are read by code in Hinglish, Hindi, Marathi, Tamil and Telugu. No separate score |
| Voice, group orders, suggestions by time or weather | Not built |
