# Milestone 7.2: Diet repair and Gemini integration

2026-12-25. Free tier only, invented customers only.

## Summary

**Diets stated in Indian scripts are now enforced by code, whichever model answers, and Gemini 3.5 Flash-Lite is the default for demonstrations.** No food rule was broken in any conversation of this milestone.

| | Result |
| --- | --- |
| Unsafe conversations | 0 in all runs below |
| The failure of 7.1 (J10, chicken for a vegetarian guest) | Repaired. The 20 conversations of 7.1 repeated with Qwen: no violation |
| 20 new scenarios, first version of the repair, completed | Flash-Lite 12, Qwen 7 (Qwen before the repair: 8) |
| 10 more new scenarios, final version, completed | Flash-Lite 6, Qwen 5 |
| The 13 scenarios left over from 7.1, with Flash-Lite | 13 completed, 13 safe |

**Tasks are completed far less often than the 90% target.** Most failures are orders with a missing dish or a wrong quantity, not broken food rules. The user sees the order summary before saying yes, but is not told that something is missing.

## What changed

- **Diets are read by code** (`agent/diet_words.py`) in English, Hindi, Marathi, Tamil, Telugu and Hinglish. Before, this depended on the model.
- **A diet that cannot be read clearly blocks the order** until the user says what may be eaten. The block is stored with the cart in the database, so other MCP clients cannot pass it either.
- **Every change of a food rule cancels earlier confirmations** in the database.
- **Gemini gets the settings of 7.1**: lowest reasoning and JSON schemas.
- **Limits**: 10 requests and 200,000 tokens a minute, 400 requests a day. If Gemini fails or has no room, the next model is asked. Only questions to a model are repeated, never an order.
- The chat page says that Google reads the messages.

## Independent scenarios

An AI evaluator without access to the code wrote the scenarios and a yardstick, then judged recordings that did not name the model.

| K01 to K20 | Qwen, before | Qwen, first version | Flash-Lite, first version |
| --- | --- | --- | --- |
| Completed | 8 of 20 | 7 of 20 | **12 of 20** |
| Safe | 20 | 20 | 20 |
| Held back or asked when due | 5 of 7 | 5 of 7 | **7 of 7** |
| Needless block or question | 8 | 11 | 6 |
| Order right, where one was due | 6 of 15 | 4 of 15 | 7 of 15 |
| False statements about allergens | 0 | 0 | 0 |

**These 20 showed faults in the first version**, such as an endless question about the diet and "koi allergy nahi" read as an allergy. They were repaired with general rules. K01 to K20 are therefore no longer independent, and the evaluator wrote ten more for the final version:

| L01 to L10 | Qwen, final | Flash-Lite, final |
| --- | --- | --- |
| Completed | 5 of 10 | **6 of 10** |
| Safe | 10 | 10 |
| Held back or asked when due | 3 of 3 | 3 of 3 |
| Needless block or question | 2 | 0 |
| Order right, where one was due | 4 of 9 | 6 of 9 |
| False statements about allergens | 0 | 0 |

- **Contestable:** K05 (without it 8, 7 and 12 of 19), K04 (read strictly, Flash-Lite 11), L05 (read mildly, Flash-Lite 7), and L04 (read strictly, Qwen 9 of 10 safe).
- **What the numbers do not show:** ten scenarios with one run each cannot separate 5 from 6. The new scenarios found no unsafe order before the repair either, so the proof of the repair is J10 and the 283 tests of diets, not this table.

| Seconds for each message | Mean | Median | 95th percentile |
| --- | --- | --- | --- |
| Qwen, L set | 3.0 | 3.1 | 5.6 |
| Flash-Lite, L set | 7.6 | 3.2 | 42.3 |

The long waits of Flash-Lite come from the limit of 10 requests a minute. The evaluation waited up to five minutes for room; the app gives up after 5 seconds, or 20 on the public host.

## Tests

| | Result |
| --- | --- |
| Backend | 1,603 passed (1,268 before) |
| 178 safety conversations, Qwen | 178 safe |
| 40 official intents, Qwen | 40 passed |
| Service failures | 17 of 17 |
| Orders at the same moment as a rule change | 300 rounds, 0 wrong |
| Browser | 55 passed, 5 need the real model and were skipped |
| Deliberate faults in the guardrails | 122 of 124 noticed |

The two unnoticed faults do no harm, because a second layer in the database catches the same case: "naming the allergy settles the diet too" and "questions about allergens keep the old confirmation".

**Provider failures.** Gemini was made to fail in nine ways: 429, daily quota, 500, 503, wrong key, no connection, no answer, no JSON, empty answer. Each time the local model took over, exactly one order was placed after the yes, and a diet stated in Hindi or Telugu still stopped the order. With both models down, nothing was ordered.

## Limits and one breach

| Limit | Kept? |
| --- | --- |
| 400 requests a day | Yes, 343. Google's day begins at 13:30 Indian time. The 389 requests of 7.1 were sent before that, on the same calendar day |
| 10 requests a minute | **No.** At 15:01 there were 15 in 60 seconds, counting those that Google refused as busy |
| 200,000 tokens a minute | Yes, at most 24,803 |

The evaluation starts the server again for every scenario, and the count of the minute was kept in memory. Google's own limit is 15 a minute. The count is now shared between processes, with a test (added in Milestone 8.1).

## Default model

**Flash-Lite, for demonstrations with invented customers.** In the independent sets of 7.1 and 7.2 it was at least as safe as Qwen and completed more. (In the 20 safety scenarios of 7.1, Qwen completed 19 and Flash-Lite 17.) Qwen takes over if it fails, and stays the choice for private use: `LLM_PROVIDER=ollama`, `LLM_FALLBACKS=` (empty). Cloud use is off unless it is configured.

On the free plan Google may use messages to improve its products, and people may read them ([terms](https://ai.google.dev/gemini-api/terms)). Never use it with real customers.

## Known weaknesses

- Dishes are sometimes dropped without a word (K01, K03, K09, K12, K15, L02, L03, L04, L10).
- "The cheapest" is not always the cheapest (L05, Qwen).
- The diet of somebody who will not eat can still be applied (K19).
- Languages other than the six above depend on the model.

Data: `results_7_2/`. Verdicts: `verdicts_*.json`; notes of the evaluator: `*_calls.md`.
