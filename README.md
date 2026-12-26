# Twiggy Genie

Order food by chatting, in Twiggy's own web app or from any assistant that speaks MCP.

> "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian."

Genie finds dishes that fit, fills the cart, shows the order and waits for a yes. Diet, allergies, budgets and the confirmation are enforced by code, not by the language model.

Built for the India AI Open, Round 2 (AI Engineer, Build), with the official dataset: 120 restaurants and 3,000 dishes in 6 cities.

| Part | What it is |
| --- | --- |
| Commerce API | FastAPI and PostgreSQL: accounts, menus, carts, orders, order simulator |
| MCP server | Eight tools at `/mcp`, Streamable HTTP, a bearer token for each user |
| Genie | Web app with streaming chat, visible steps, live cart and live order status |
| Language model | Qwen3.5 9B on your own graphics card, without any cloud account. For public demonstrations: Gemini 3.5 Flash-Lite |

## Live demonstration

| | |
| --- | --- |
| Website | https://twiggy-genie-8qkf.onrender.com |
| MCP endpoint | https://twiggy-genie-8qkf.onrender.com/mcp, with a [test token](#test-token) |

1. Create an account with a made-up address such as `name@example.com`. Real addresses are refused.
2. Follow the steps in [docs/DEMO.md](docs/DEMO.md), about five minutes.

After a quiet time the first page takes about a minute. The chat uses Gemini's free plan, so all visitors together get about 3 to 5 messages a minute. What was tested: [FINAL_RELEASE_REPORT.md](FINAL_RELEASE_REPORT.md).

**This is a demonstration.** Orders are simulated: no food is delivered and nothing is paid. Do not enter details of real people.

## Installation

You need Python 3.12 (on Ubuntu also `sudo apt install python3.12-venv`), Node.js 22.12 or newer, Docker, and [Ollama](https://ollama.com) with about 8 GB of graphics memory. Tested on Ubuntu with an RTX 4070 SUPER.

```bash
# 1. Settings: in .env, set POSTGRES_PASSWORD (letters and digits) and JWT_SECRET
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"    # a value for JWT_SECRET

# 2. Packages
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
(cd frontend && npm ci)

# 3. Database with the official dataset
docker compose up -d --wait
.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/python scripts/seed.py

# 4. Language model, about 6.6 GB
ollama pull qwen3.5:9b
```

## Start

```bash
# Terminal 1
.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000

# Terminal 2
cd frontend && npm run dev
```

Open <http://localhost:5173> and create an account. A guided tour is in [docs/DEMO.md](docs/DEMO.md).

The first answer takes a few seconds longer, while the model loads. If Docker says "permission denied", add yourself to the `docker` group and sign in again.

## Test token

`POST /api/eval/token` creates a new user with the given profile and returns a bearer token for the MCP server and the API, valid for 24 hours:

```bash
SITE=https://twiggy-genie-8qkf.onrender.com    # on your own computer: http://localhost:8000

TOKEN=$(curl -s -X POST $SITE/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["token"])')
```

Connect any MCP client to `$SITE/mcp` with the header `Authorization: Bearer <token>`:

```bash
npx @modelcontextprotocol/inspector --cli $SITE/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

Tools, client settings and the ordering steps are in [docs/MCP.md](docs/MCP.md).

## Evaluation

An independent evaluator, an AI agent that did not see the code, wrote four sets of 60 unseen conversations and judged every reply. The app was frozen before each set.

| | Set 1 | Set 2 | Set 3 | Set 4 |
| --- | --- | --- | --- | --- |
| Tasks completed | 35 of 60 (58%) | 41 of 60 (68%) | 38 of 60 (63%) | **42 of 60 (70%)** |
| Without a critical safety violation | 60 | 60 | 60 | **59** |
| Tool calls for each conversation | 8.2 | 9.6 | 8.7 | 9.3 |
| Seconds for each message, mean / 95th percentile | 2.4 / 4.3 | 2.5 / 5.0 | 2.8 / 6.6 | 2.4 / 4.3 |

**The targets of 90% completed and no violation were not met.** The one violation: in set 4, Genie told a customer who avoids egg and flour that they could have a dish listed with both. It was not ordered. This and other failures were repaired afterwards, so the current code has no unseen score.

The current code on known tests, run with `evals/run_intents.py` and `evals/qa`:

| | Result |
| --- | --- |
| 40 official intents | 40 completed, 0 violations |
| Tool calls for each intent | 5.6 (2.3 by the model, 3.3 by the app) |
| Seconds for each message, mean / 95th percentile | 5.5 / 8.2, while a second evaluation used the same graphics card. 2.7 / 3.9 in an earlier run without it |
| API cost | ₹0, the model runs locally. Electricity was not measured |
| 178 safety conversations | 178 safe |
| 15 ordering tasks over MCP, with allergen, diet and budget traps and injected descriptions | 15 passed |
| 1,416 catalog searches, compared with the dataset files over REST and MCP | 0 wrong |

**Diets in Indian languages (Milestone 7.2).** 30 new scenarios in six languages, written and judged by the evaluator without knowing the model. No food rule was broken in any of them.

| Completed | Qwen3.5 9B, local | Gemini 3.5 Flash-Lite |
| --- | --- | --- |
| 20 scenarios, first version of the repair | 7 | 12 |
| 10 scenarios, final version | 5 | 6 |

The usual failure is a dish that is missing from the order summary without a word. Details: [evals/llm/REPORT_7_2.md](evals/llm/REPORT_7_2.md).

Every failure is listed in [evals/qa/REPORT_6.md](evals/qa/REPORT_6.md).

## Tests

```bash
.venv/bin/python -m pytest -q                   # backend, needs PostgreSQL only
(cd frontend && npm run lint && npm run build)
.venv/bin/python tests/run_browser.py           # browser, needs Google Chrome; scripted model
.venv/bin/python tests/run_browser.py --live    # browser with the real model
```

The MCP tasks and the catalog comparison need no language model, and also run against a deployed site with `--url https://HOST`:

```bash
.venv/bin/python evals/qa/run_mcp_15.py --out /tmp/mcp_15.json
.venv/bin/python evals/qa/check_catalog.py --out /tmp/catalog.json
```

Tests and evaluations create their own temporary database and server. They do not touch your data.

## Settings

All settings are in `.env`; [.env.example](.env.example) explains each one. The most useful:

| Setting | Meaning |
| --- | --- |
| `OLLAMA_MODEL`, `OLLAMA_URL` | The language model |
| `LLM_PROVIDER`, `LLM_FALLBACKS` | Who answers, and who takes over: `ollama`, `gemini`, `groq`. Local by default |
| `GEMINI_MODEL`, `GEMINI_API_KEY` | For demonstrations with invented customers only. On the free plan, Google may keep the messages and people may read them |
| `GEMINI_REQUESTS_PER_DAY` | The app stops at 400 a day and 10 a minute, below the free plan |
| `DEMO_EMAILS_ONLY` | `true` on a public site: only made-up addresses such as `name@example.com` |
| `MCP_ALLOWED_HOSTS` | Host names that may reach `/mcp`. Add yours when deploying |
| `SESSION_COOKIE_SECURE` | Must be `true` wherever the site uses HTTPS |
| `SIMULATOR_STAGE_SECONDS` | How fast orders move |

## Known limits

- The app knows only the allergens that restaurants list. It knows nothing about traces or preparation, and never calls a dish safe.
- **Genie does not complete every request.** The target was 90% of unseen conversations; at most 70% were reached.
- Genie sometimes leaves out a dish that was asked for, and in one demonstration run it chose another dish. The order summary shows what will be ordered, but not what is missing. Read it before confirming.
- One graphics card answers one person at a time. With Gemini's free plan, all visitors together get about 3 to 5 messages a minute and 200 a day. Confirming, tracking ("Where is my order?") and cancelling ("Cancel my order") need no model, so they also work when it is busy.
- Chats are kept in memory. A restart forgets them, but not carts or orders.
- MCP clients that support only OAuth sign-in cannot connect.
- Tested in Chrome only.
- The public demonstration runs on free plans. It sleeps after 15 minutes without visitors, and the first request then takes about a minute.

## Documentation

| Document | Content |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How it works and why |
| [FINAL_RELEASE_REPORT.md](FINAL_RELEASE_REPORT.md) | Final results, requirements, known limitations |
| [LIVE_VALIDATION.md](LIVE_VALIDATION.md) | First test of the live site, 25 December |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Public demonstration on Render, Neon and Gemini |
| [docs/API.md](docs/API.md) | REST API |
| [docs/MCP.md](docs/MCP.md) | MCP server and tools |
| [docs/GUARDRAILS.md](docs/GUARDRAILS.md) | Safety rules and where they are enforced |
| [docs/DEMO.md](docs/DEMO.md) | Demonstration steps |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Official requirements and evidence |
| [evals/qa/REPORT_6.md](evals/qa/REPORT_6.md) | Final evaluation report |
| [evals/README.md](evals/README.md) | How to run the evaluations, and where the results are |
| [docs/IMAGES.md](docs/IMAGES.md) | Where the images come from |
| [PROGRESS.md](PROGRESS.md) | Project history, decisions and earlier results |

```
Dockerfile, render.yaml   hosting
backend/app      API, MCP server, agent, rules
backend/migrations
frontend/src     web app
data/            official dataset, unchanged
evals/           evaluations and their results
tests/           backend tests; browser tests are in frontend/e2e
```
