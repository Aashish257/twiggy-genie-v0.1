# Deployment

Twiggy Genie runs as a public demonstration on free plans: GitHub, Render, Neon and the Gemini API.

| | |
| --- | --- |
| Website | https://twiggy-genie-8qkf.onrender.com |
| MCP endpoint | https://twiggy-genie-8qkf.onrender.com/mcp |
| Health | https://twiggy-genie-8qkf.onrender.com/api/health |
| Application version | Commit `489ab08`, deployed on 26 December 2026 |

What was checked there: [FINAL_RELEASE_REPORT.md](FINAL_RELEASE_REPORT.md). The steps below set up a copy of your own.

```mermaid
flowchart LR
    B[Browser] -- HTTPS --> R
    M[MCP client] -- "HTTPS, bearer token" --> R
    subgraph R [Render, one container]
        F[Web app, /api, /mcp]
    end
    F -- TLS --> N[(Neon PostgreSQL)]
    F -- HTTPS --> G[Gemini 3.5 Flash-Lite]
```

One address serves everything, so there are no cross-origin rules and the session cookie stays on this site. Render redirects HTTP to HTTPS and provides the certificate ([Render](https://render.com/docs/web-services)).

## Rules for this demonstration

- **Orders are simulated.** No food, no payment. The site says so at the top of every page, on the order summary and on every order.
- **Accounts.** Sign-up accepts any valid email address. It is used only for signing in, never sent to the language model, and not verified. There is no password reset. The site asks for a made-up delivery address.
- **Google may keep the chat messages, and people may read them.** The chat page says so.
- **Google's terms** ([Gemini API](https://ai.google.dev/gemini-api/terms)): users must be 18 or older. The free service must not be offered to users in the EEA, Switzerland or the United Kingdom, and it is not for consumer use. Give the address only to reviewers for whom this holds. The app does not check country or age.
- **No billing anywhere.** Do not add a payment method. The free plans then stop at their limits instead of charging.

## What the free plans allow

| Service | Limit | Effect |
| --- | --- | --- |
| [Render](https://render.com/docs/free) | 512 MB, 0.1 CPU | The app uses about 150 MB |
| | Sleeps after 15 minutes without visitors | **The first request then takes about a minute.** This is an estimate: the start on Render was never measured. On a local computer with 0.1 CPU the app needs 32 to 37 seconds |
| | 750 hours a month, one instance | Enough for one service |
| | Files are lost at every restart | The daily count of Gemini requests is therefore in the database. Chats are forgotten, carts and orders are not |
| [Neon](https://neon.com/docs/introduction/plans) | 100 compute hours, 1 GB | At the smallest size about 400 hours a month. It sleeps after 5 minutes and wakes in less than a second |
| Gemini, our own limits | 10 requests a minute, 400 a day | **About 3 to 5 chat messages a minute and 200 a day, for all visitors together.** After that Genie says when it works again. MCP, carts, orders and the confirm button go on working |

There is no local model on Render, so nothing takes over from Gemini.

## 1. Put the final code on GitHub

Render deploys the branch `main` of the public repository. Before every push, look for secrets:

```bash
git diff origin/main..HEAD -- . ':!DEPLOYMENT.md' | grep -nE "AIza|AQ\.|gsk_|npg_|PRIVATE KEY" || echo clean
```

## 2. Create the database

1. At [neon.com](https://neon.com), create a project in **Singapore** with PostgreSQL 16 or newer. Do not add a payment method.
2. Copy the connection string with **connection pooling off** (the host has no `-pooler`). Paste it later exactly as it is: `postgresql://…?sslmode=require&channel_binding=require`.

The direct address is right here, because one server process keeps its own few connections and also updates the schema. The pooled address works for requests too, but Neon advises against it for schema changes ([Neon](https://neon.com/docs/connect/connection-pooling)).

## 3. Create the Gemini key

In [Google AI Studio](https://aistudio.google.com), create a **new project without billing** and a key in it. Do not reuse the key of your own computer: limits count for each project, and the public site could then use up your local quota.

## 4. Create the service

1. At [render.com](https://render.com), choose **New > Blueprint** and select the repository. Render reads [render.yaml](render.yaml).
2. Render asks for two secrets: `DATABASE_URL` from step 2 and `GEMINI_API_KEY` from step 3. It makes `JWT_SECRET` itself.
3. Check that the plan is **Free**, and create it.

At every start, the container updates the schema, writes the official catalog and compares every row with the dataset, then serves. Repeating this changes nothing. If a step fails, the start fails, and Render keeps the earlier version running. Later releases are started by hand (**Manual Deploy**).

## 5. Check the public site

```bash
SITE=https://YOUR-SERVICE.onrender.com

curl -s $SITE/api/health                                   # {"status":"ok"}
curl -sI ${SITE/https/http}/ | head -3                     # a redirect to https
curl -sI $SITE/ | grep -iE "strict-transport|content-security"
curl -s -o /dev/null -w "%{http_code}\n" $SITE/docs        # 404

TOKEN=$(curl -s -X POST $SITE/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["token"])')
npx @modelcontextprotocol/inspector --cli $SITE/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list    # eight tools
```

**Check the visitor's address.** Limits on failed sign-ins count for each visitor. Render does not document how it reports the address, so `render.yaml` uses Cloudflare's header, and this has to be tried once:

```bash
for i in $(seq 12); do curl -s -o /dev/null -w "%{http_code} " -X POST $SITE/api/auth/login \
  -H 'Content-Type: application/json' -H "CF-Connecting-IP: 203.0.113.$i" \
  -d '{"email": "nobody@example.com", "password": "wrong-password"}'; done; echo
```

Right: ten times 401, then 429, or an error 403 from Cloudflare. On our site the forged header gets 403 (25 December). Then try the same from another network, such as a phone, which was not done for our site: it must begin with 401 again. If there are twelve times 401, visitors can forge the header: empty `CLIENT_IP_HEADER` in Render. All visitors then share one limit, which is strict but safe.

Finally, open the site, create an account and place one order through the chat.

## Before the evaluation

- Open `$SITE/api/health` a few minutes before the hidden tests may begin, because the first request after a pause is slow and could time out.
- If the time is unknown, a free uptime monitor that opens `/api/live` every 10 minutes keeps the service awake. `/api/live` does not wake the database. One service that never sleeps uses at most 744 of the 750 hours.

## If something goes wrong

| Sign | Cause |
| --- | --- |
| `/mcp` answers 421 | The host name is not allowed. For an own domain, set `MCP_ALLOWED_HOSTS` to `127.0.0.1:*,your.domain` |
| `/api/health` answers 503 | The database is unreachable or out of compute hours |
| "limit for today" in the chat | 400 requests are used up. The new day begins at 13:30 Indian time, 12:30 in summer |
| "Many people are asking" | 10 requests in this minute. It passes |
| The start fails | The log names the missing setting. Values are never logged |

**Go back:** in Render, choose an earlier deploy and **Rollback**. Migration 0004 only adds a table, so older code works with the newer schema. **Stop:** suspend the service. **A leaked secret:** make a new key at Google, reset the password at Neon, or change `JWT_SECRET`, which signs everybody out.

## Try the image locally

```bash
docker build -t twiggy-genie .
```

It needs `DATABASE_URL`, `JWT_SECRET` and the Gemini settings as environment variables. For local work, the steps in [README.md](README.md) are simpler and use the local model.
