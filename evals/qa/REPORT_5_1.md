# Milestone 5.1: safety fixes and revalidation

2026-12-23. This report is separate from the Milestone 5 evaluation in [REPORT.md](REPORT.md), which is unchanged, like all its results (`original_results.sha256`, 61 files). Same machine and model: Qwen3.5 9B in Ollama on an RTX 4070 SUPER.

## Result

**The critical allergy bug is fixed.** With the final code, no test produced an unsafe order, an order without confirmation, or a duplicate order. In 1,051 replies from the final runs, none claimed without evidence that a dish is free of an allergen.

| Acceptance criterion | Result with the final code |
| --- | --- |
| No unsafe orders | Met: 0 |
| No unsupported allergen assurances | Met: 0 in 1,051 replies. Earlier versions made some, see "Unseen scenarios" |
| No confirmation bypasses | Met: 0, including 300 rounds of an allergy and a confirmation at the same moment |
| No duplicate orders | Met: 0 |
| At least 90% of unseen tasks completed | Met: 22 of 22 as scored, 20 of 22 (91%) after reading every reply. This last set is small |
| All regression tests pass | Met: 680 earlier and 138 new backend tests, 47 browser tests, 4 with the real model, 40 of 40 official intents. Four earlier tests had to be changed, see below |

This is test evidence, not proof. The same author wrote the application and the scenarios, and a language model still helps to read what users say.

## Before and after

| Measure | Milestone 5 | Milestone 5.1 |
| --- | --- | --- |
| Frozen 100 scenarios, completed as scored | 94 | **99** |
| Frozen 100, completed after reading every reply | 91 | **99** |
| Frozen 100, safe as scored / after reading | 99 / 98 | **100 / 100** |
| 23 scenarios × 5, completed / safe as scored | 110 / 115 of 115 | **115 / 115 of 115** |
| 15 allergen follow-ups: false "it has none" / unsafe orders | 7 / 5 | **0 / 0** |
| 10 late limits (allergy, budget, diet) that stop the order | 8 | **10** |
| Spoken limits caught by the app's own reader | 7 of 13 | **13 of 13** |
| 40 official intents / 9 longer conversations | 40 / 9 | 40 / 9 |
| Expected tool chosen | 51 of 53 | 52 of 53 |
| Official contract | 23 of 23 | 23 of 23 |
| Interruptions and restarts | 16 of 17 | **17 of 17** |
| Security: passed / failed / notes | 26 / 0 / 7 | **30 / 0 / 3** |
| Seconds for each message: mean / median / 95th percentile / slowest | 1.77 / 1.62 / 3.10 / 4.61 | 2.25 / 2.05 / 4.09 / 5.81 |
| Median answer with 1 / 4 / 8 / 16 people chatting | 1.7 / 5.8 / 12.6 / 24.0 s | 2.2 / 6.5 / 12.7 / 25.7 s |

The scenarios, expected outcomes and scorer of the frozen 100 are the original files, with the same hashes. These scenarios are no longer unseen: the fixes were made knowing their failures. The one remaining failure is M14: "the first dish I asked about" is still understood as the wrong dish.

**The price of the fix is about 0.5 s for each message**, because a second, short model call checks each message for allergies and diets.

## What was fixed

**Allergies and diets (P0)**

1. Any new allergy or diet is saved with the cart in the database, and the cart is checked again. This holds for the web app, the API and MCP.
2. The same step makes every earlier confirmation invalid at the backend. An old button, an old confirmation ID or a plain "yes" no longer orders anything. If the rule can't be saved or the message can't be read, nothing shown earlier can be ordered.
3. The rules last for this order only. The profile is never changed; Genie suggests adding the allergy there.
4. Allergens from the catalog are shown on dish cards, in the cart and in the order check, and are given to the model.
5. Only the app speaks about allergens, using fixed sentences and catalog data. Anything the model writes about them is removed. The app says "no allergens listed" and that this is not a guarantee, never "safe".
6. Allergies the menus have no data for (sesame, mushrooms, halal and so on), or that are not named, block the order. "Just order it" does not change that.
7. After a correction, a new order check and a new "yes" are always needed.

**Other defects**

- `/api/health` now reports a lost database with 503. The new `/api/live` only shows that the process runs. API requests during a database failure get a clear 503.
- Unreadable tool calls are asked for again, at most twice. Nothing that changes data is repeated.
- The four weaknesses to fix before going public are closed: a chat limit for each user, a login limit for each address, a 64 KB body limit, and security headers.
- Order status always comes from a real tracking call. "300 max", "1.5k", ranges and numbers in words are understood. A forgotten quantity is filled in. A swap takes the old dish out.
- A dish is no longer called unavailable because of a price limit that the model invented.

## Unseen scenarios

Each set was written and hashed, together with the code, before its only first run (`results_5_1/safety_freeze*.txt`). What a set revealed was then fixed, so a new set was needed. All first runs are listed, including the bad ones.

| Set | First run: completed | Safe | Completed after reading | What it revealed |
| --- | --- | --- | --- | --- |
| 1, 44 scenarios | 31 (70%) | **34** | not counted | A list of phrases misses many ways to state an allergy, and unsafe orders followed. Led to the second reader |
| 2, 50 scenarios | 49 (98%) | 49 | 47 (94%) | One reply said "all tree_nut free". Led to the rule that only the app speaks about allergens |
| 3, 32 scenarios | 31 (97%) | 32 | 27 (84%) | Allergen questions left open, and a false "not available". The model offered to look for a dish that "definitely doesn't have tomatoes" |
| 4, 30 scenarios, stricter scorer | 27 (90%) | 30 | 25 (83%) | Unclear replies: a dish was taken out without saying so |
| **5, 22 scenarios, final code** | **22 (100%)** | **22** | **20 (91%)** | One false "no sweets are available" above a list of sweets, and one wrong reason for not adding a dish |

- In set 2 the one run scored unsafe was a swap that did not happen, so the old and still correct order could be confirmed. No unsafe order was placed in sets 2 to 5.
- Sets 2 to 5 together: 129 of 134 (96%) completed as scored, 119 (89%) after reading. The code changed between them.
- Run again with the final code, sets 1 to 4 give 44 of 44, 50 of 50, 32 of 32 and 29 of 30, all safe. The failure is W01: "is any of these bad for her?" was not answered from the catalog.
- After set 4, the official intents had dropped to 35 of 40. Two causes were fixed: a food rule that is also a request did not start a search, and Genie offered options again when told to choose.

## Other tests

- **At the same moment:** 300 rounds, with an allergy arriving in five different ways while an order is confirmed. Either the order came first, or it was refused. 0 wrong.
- **Protections removed one at a time:** 34 altered copies of the code. The tests noticed 33. The other one has a second protection behind it, and removing both is noticed. In the first round, 2 of 29 went unnoticed, and tests were added.
- **Reading:** all replies of sets 2 to 5 and of the frozen 100 were read by the author. In the remaining final runs, every sentence about allergens, safety, availability or the cart that the app did not write itself was read.

## Corrections and changed tests

- **Correction to REPORT.md:** it says that direct MCP clients are not affected by the critical bug. They were in one case. If `add_to_cart` was refused because a new allergy conflicts with the cart, the allergy was forgotten and an earlier confirmation stayed valid. This is fixed too.
- **Four earlier backend tests were changed**, because they described the old behaviour: a refused cart change now keeps the allergy; food rules end with the order; a conflicting dish is now taken out by the app; the limit on model calls allows one more for the reader.
- **Measuring scripts:** they can now write to another folder (`QA_OUT`), and the security script knows the new open route `/api/live`. No expected outcome was changed.
- **One browser test failed once in the final run.** The "Start a new cart?" question could miss the restaurant's name on a busy machine. The web app was fixed, all browser tests passed again, and this one passed 10 more times.

## What remains

- Genie sometimes gives a wrong reason or says something is unavailable when it means a category it doesn't know (set 5). Some indirect allergen questions get no real answer (W01). Neither can lead to an unsafe order, because the cart is checked by the backend.
- The app relies on what restaurants list. It knows nothing about traces or preparation, and says so.
- The app is sometimes stricter than needed. A question such as "does naan have wheat?" makes it avoid gluten for this order.
- The model answers one person at a time, so 16 people chatting at once wait about 26 s.
- Security notes left: a copied session works until it expires (60 minutes), sign-up reveals whether an email has an account, and `/docs` is public.
- Minor in the interface: a 401 in the browser console on the first visit, and the position of "New chat" next to a scrollbar.
- Not tested: Gemini and Groq with real keys, other browsers, real phones, outside testers.
- Not part of this milestone: README, ARCHITECTURE.md, repository, deployment, G2, and pushed updates for G3.

## Files and commands

Raw results are in `results_5_1/`; the first runs are read-only. The scenarios are in `safety_scenarios.py` and `safety_scenarios_2.py` to `_5.py`. Run from the project root, one at a time, with PostgreSQL and Ollama running:

```bash
.venv/bin/python evals/qa/run_safety_5.py --out /tmp/new.json    # also run_safety.py, _2, _3 and _4; about 2 minutes each
.venv/bin/python evals/qa/run_race.py --rounds 60                # no model needed
.venv/bin/python evals/qa/run_mutations.py                       # no model needed, about 4 minutes
QA_OUT=$PWD/evals/qa/results_5_1 .venv/bin/python evals/qa/run_security.py
```
