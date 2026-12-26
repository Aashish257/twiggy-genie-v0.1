# Final release report

**Twiggy Genie**, India AI Open Round 2 (AI Engineer, Build). Milestone 9.1, checked on 26 December 2026.

| | |
| --- | --- |
| Website | https://twiggy-genie-8qkf.onrender.com |
| MCP endpoint | https://twiggy-genie-8qkf.onrender.com/mcp (bearer token for each user) |
| Test token | `POST https://twiggy-genie-8qkf.onrender.com/api/eval/token` |
| Repository | https://github.com/Aashish257/twiggy-genie-v0.1 (public, created 25 December 2026, 14:10 IST) |
| Deployed application | Commit `489ab089aa9a687b2b2355f262ce1b5f1393a611`. The commit after it changes only documents, tests and results, so no new deployment is needed |

## Verdict

**Ready to submit, with one known weakness: the language model.** The API, the MCP server and every order rule passed all checks, on this computer and on the live site. No defect was found that blocks the submission, and the application code was not changed.

Genie does not complete every request. In the last large test with unseen conversations it completed **70%**, and the target was 90%. That number is from an earlier version and was not measured again.

## Test results

All of these are from 26 December, on the deployed commit.

### On this computer

| Check | Result |
| --- | --- |
| Backend tests | 1,708 passed, 0 failed |
| Frontend build and lint | Passed, no warnings |
| Browser tests, desktop and phone size (scripted model) | **First run: 89 passed, 2 failed. Repeat: 91 passed, 0 failed.** 31 skipped in both, because they apply to one size only. See below |
| Browser with the real local model | 4 passed |
| Official MCP contract | 23 of 23 |
| 40 official intents, local model | 40 completed, 0 violations |
| Safety conversations, local model | 178 of 178 safe |
| Attack tests | 30 passed, 0 failed, 3 notes. The first run had a fourth note, see below |
| Service failures (server or database stops, connection lost) | 17 of 17 |
| An allergy and a confirmation at the same moment | 1,000 rounds, 0 wrong |
| README setup in a clean clone | Packages install, dataset check and web build passed |
| Dataset | 120 restaurants and 3,000 dishes in the database; 16 dataset tests passed |

The official intents took 5.65 tool calls each (2.3 by the model, 3.35 by the app) and 4.2 seconds for each message (95th percentile 6.3), at no API cost. Another program was using the computer. Without it, an earlier run took 2.7 seconds.

**The two failed browser tests** were one test, at two screen sizes. The app was right: after a lost connection it found the order and showed it once. The test still expected the old headline "accepted your order", which is now "Accepted · simulated". It failed only when the computer was slow enough for the order to reach that stage. The test now expects exactly the new headlines and checks everything else as before. **Final run with the corrected test: 91 passed, 0 failed, 31 skipped.**

**The fourth note** in the attack tests was also caused by the busy computer. The check sends 60 messages to reach the limit of 30 a minute, and was too slow to reach it. It passed in the repeat.

**The three notes** are known and accepted:

- A copied session cookie works until it expires, after at most 60 minutes.
- Sign-up says when an address already has an account.
- The API description can be read by anyone.

### On the live site

| Check | Result |
| --- | --- |
| Deployed version | The JavaScript and CSS files have the same content hashes as a build of the deployed commit. The server has the repairs of Milestone 8.6 |
| Health, HTTPS, security headers | Passed. Answers in 0.4 to 0.6 seconds |
| API: accounts, profile, sessions, separation of customers, limits | 36 of 36 |
| All restaurants and dishes compared with the official files | 120 and 3,000, no difference |
| All eight MCP tools, with the official client | 23 of 23 |
| MCP Inspector 2.20.0 | Lists the eight tools and searches |
| All order stages | Accepted after 32 seconds, preparing 63, on the way 182, delivered 302 |
| Sign-up, sign-in, profile, notices on simulated orders and privacy | 28 of 28, desktop and phone size |
| Seven screens at 320, 390, 412, 768 and 1,366 pixels | No layout or accessibility violation (automatic check, WCAG 2.2 AA) |
| Order, tracking and cancellation in the chat, phone size | Passed, without a Gemini request |
| The same on desktop, starting with "A masala dosa under ₹400" | Passed with Gemini: ₹272, ordered only after the confirmation |

**Tracking and cancelling in the chat now work on the live site.** On 25 December both had been refused because of Gemini's limits.

**Chrome's "aborted" requests.** The screen check first gave 42 of 45, and 41 of 45 in a repeat. The failures were chat requests that Chrome logged as aborted. The likely reason is that the app stops reading when it has the final answer. The corrected script checks on the server and on the page that every answer is complete, shows how many requests were logged as aborted, and fails on any other error. With it, all 55 checks passed, and all 7 for the order in the chat; no request was logged as aborted in these runs. With the language model switched off on purpose, the script fails, as it should.

**Gemini requests: 5 counted.** One earlier message was not counted, because of a mistake in the test script. It can have used at most 8, so at most 13 in total.

## Requirements

Compared with [PROBLEM_STATEMENT.md](PROBLEM_STATEMENT.md). Files and tests for each item: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md).

| | Requirement | Status |
| --- | --- | --- |
| M1 | Accounts, profile, cart and orders for each user | **Met** |
| M2 | Search and filters, menus, carts, order stages, closed restaurants | **Met** |
| M3 | Eight MCP tools, typed, sign-in for each user, confirmation, a real client | **Met.** Tested with MCP Inspector, not with Claude Desktop or Cursor |
| M4 | Ordering in natural language, several turns, one question, preview and "yes" | **Partially met.** Every feature works, but not in every conversation: at most 70% of unseen ones were completed |
| M5 | Allergens, diet, ₹2,000 and hidden instructions, enforced in code | **Met.** Two violations were found in earlier unseen tests and repaired. See the limitations |
| M6 | Script for at least 25 intents, results in the README | **Met**, all 40 |
| G1 | Streaming and visible steps | **Met** |
| G2 | Memory of past orders | **Met**, only if the user turns it on |
| G3 | Live tracking in the chat | **Met** |
| | Token for the tests, `/mcp`, public repository | **Met.** The owner confirms that the creation date is after the brief unlocked |
| | Deployment, README, ARCHITECTURE.md, tests | **Met** |
| Bonus | Hinglish | **Partially met.** Works in many cases, no score of its own |
| Bonus | Voice, group orders, suggestions by time or weather | **Unmet**, not built |

## How reliable is the model?

These results are from earlier milestones and were not repeated. An independent evaluator, an AI agent that had not seen the code, wrote and judged the conversations.

| Unseen test | Model | Completed | Critical violations |
| --- | --- | --- | --- |
| Set 1, 60 conversations | Qwen3.5 9B, local | 58% | 0 |
| Set 2, 60 conversations | Qwen3.5 9B, local | 68% | 0 |
| Set 3, 60 conversations | Qwen3.5 9B, local | 63% | 0 |
| Set 4, 60 conversations | Qwen3.5 9B, local | **70%** | **1** |
| 20 scenarios in six languages | Qwen / Gemini | 7 / 12 of 20 | 0 |
| 10 scenarios in six languages, final version | Qwen / Gemini | 5 / 6 of 10 | 0 |

- **The violation in set 4:** Genie told a customer who avoids egg and flour that they could have a dish listed with both. It was not ordered.
- **A second violation**, in a separate language test: a Hindi message said that a guest was vegetarian, and chicken stayed in the order.
- **Both were repaired.** Since then, only the 30 scenarios in six languages were unseen.
- **The perfect scores above are for known tasks.** The 40 intents and the 178 safety conversations were used during development.
- **The usual failure** is a dish that is missing from the order summary without a word. The customer sees the summary before confirming.
- **A wrong dish, found in the final check.** The steps of [docs/DEMO.md](docs/DEMO.md) were run with the local model. In the first run, "8 masala dosas" gave a summary with 8 × Idli Sambar, right after a step about idli. No food rule was broken, and the summary named the wrong dish before the confirmation. In 9 more tries in the same chat and 9 after "New chat" the dish was right. The application is frozen, so this was not repaired. The demo now says to choose "New chat" first.
- **The live site uses Gemini 3.5 Flash-Lite.** The 40 intents and the 178 safety conversations ran with the local Qwen model. The rules in code are the same for both.

## Known limitations

**The live site**

- **Several people at once can be refused.** Gemini's free plan allows this app 10 requests a minute and 400 a day, for all visitors together, and a message about food can take up to 8. MCP, the API, confirming, tracking and cancelling do not need Gemini.
- **The first visit can be slow.** Render's free plan stops the site after 15 minutes without visitors. The start was not measured, because the site never slept during the tests. Expect about a minute.
- **One error 502** on 25 December was never explained. It did not appear today.
- A restart forgets the chat, but not the cart or orders.

**Food and safety**

- The app knows only the seven allergens that the menus list, and nothing about traces or preparation. Other allergies block the order.
- The server cannot know whether an outside assistant really asked its user before ordering. It checks everything else.

**Not tested**

- Safari, Firefox, a real phone and a screen reader.
- Many customers at once on the live site.

## Before submitting

Nothing here is a software defect. Only the owner can settle these points.

1. **Deadline and portal.** Check both on the official page.
2. **Repository date.** Confirm that 25 December, 14:10 IST, is after the brief unlocked.
3. **Permission** to publish the dataset and the problem statement in the repository.
4. **AI-generated food images.** They were cut from mockups that the owner supplied. The mockup files are marked as made with ChatGPT. Confirm that they were made in your own account, and that the competition allows such images. Details: [docs/IMAGES.md](docs/IMAGES.md). The repository also has no license file.
5. **Personal email.** Eight commits of 25 December publicly show a personal Gmail address. Removing it would mean rewriting the history.
6. **Who may use the site.** Google's terms for the free plan require users of 18 or older, outside the EEA, Switzerland and the UK.
7. **Keep the site awake** during the evaluation, with a free monitor that opens `/api/live` every 10 minutes.

A search of all commits found no password, key or token.

### Corrected after approval

- `DEPLOYMENT.md`, `docs/REQUIREMENTS.md`, `LIVE_VALIDATION.md`, `docs/DEMO.md`, `docs/MCP.md` and the README describe the deployed version.
- The browser test and the live script, as described above.
- New: `docs/IMAGES.md`, the origin of every image.

## Data

- Local results: `evals/qa/results_9_1`. `demo.json` holds the last six runs of the demonstration; the run with the wrong dish was not saved, only described above
- Live results: `evals/live/results_9_1`. Those with the corrected script are in its folder `corrected_script`
- Earlier results were not changed.
