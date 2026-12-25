# Evaluations

| Folder | Content |
| --- | --- |
| `run_intents.py` | **The official evaluation:** all 40 sample intents, end to end. Results in `qa/results_8_1/intents.json` |
| `run_scenarios.py`, `qa/` | Unseen conversations, safety sets, attack, race, failure and contract tests. Report: [qa/REPORT_6.md](qa/REPORT_6.md) |
| `llm/` | Comparison of language models: [REPORT_7.md](llm/REPORT_7.md), [REPORT_7_1.md](llm/REPORT_7_1.md), [REPORT_7_2.md](llm/REPORT_7_2.md) |

```bash
.venv/bin/python evals/run_intents.py        # needs PostgreSQL and Ollama
```

Every run creates its own temporary database and server. All customers are invented. The language model is the local one, unless `LLM_PROVIDER` is set in the shell.

**Not in the repository:** raw logs of the language models, the blind copies that the evaluator judged, and the copies of the code that was measured. The scenarios, the recorded conversations, the verdicts and the hashes of the code are here. Without the raw logs, these scripts cannot run: `llm/summarize.py`, `llm/summarize_71.py`, `llm/progress.py` and `llm/finish_holdout.py`.
