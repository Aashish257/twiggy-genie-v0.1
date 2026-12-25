"""Measure the configured local model by itself: native tool calls, latency, speed, GPU memory.

    .venv/bin/python evals/benchmark_llm.py
"""

import asyncio
import json
import statistics
import subprocess
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
from stack import ROOT

from app.agent.genie import SYSTEM_PROMPT
from app.agent.llm import LLMError, Message
from app.agent.providers import OllamaProvider
from app.agent.toolbox import tools_for_model
from app.config import get_agent_settings
from app.mcp_server.tools import TOOLS

# Message, expected tool (None for no tool), and arguments that must be there
CASES = [
    ("Find me a masala dosa under 250 rupees", "search_restaurants", {"max_price": 250}),
    ("Something mild from Chinese cuisine, please", "search_restaurants", {"cuisine": "Chinese"}),
    ("Show me the menu of R014", "get_menu", {"restaurant_id": "R014"}),
    ("Change D0042 in my cart to 3 plates", "add_to_cart",
     {"dish_id": "D0042", "operation": "set", "quantity": 3}),
    ("Remove D0042 from my cart", "add_to_cart", {"dish_id": "D0042", "operation": "remove"}),
    ("What is in my cart right now?", "view_cart", {}),
    ("My cart is complete, show me the final order", "preview_order", {}),
    ("Where is my latest order?", "track_order", {}),
    ("Cancel my latest order", "cancel_order", {}),
    ("Thanks, that is all for today!", None, {}),
]  # fmt: skip
CART = "\n\nCurrent facts from the app:\n- Cart: From Dosa Hut 14 (R014): 1 x Idli (D0042). Total ₹90."


def gpu() -> dict:
    query = "name,memory.used,memory.total,utilization.gpu"
    line = subprocess.run(
        ["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()[0]  # fmt: skip
    name, used, total, busy = (part.strip() for part in line.split(","))
    return {"name": name, "used_mib": int(used), "total_mib": int(total), "busy_percent": int(busy)}


async def measure(http: httpx.AsyncClient, think: bool, rounds: int) -> dict:
    settings = get_agent_settings()
    llm = OllamaProvider(
        http, settings.ollama_url, settings.ollama_model, settings.llm_context_tokens, think
    )
    tools = tools_for_model(
        [SimpleNamespace(name=t.name, input_schema=t.arguments.model_json_schema()) for t in TOOLS]
    )
    peak = {"used_mib": 0, "busy_percent": 0}

    async def watch() -> None:
        while True:
            now = await asyncio.to_thread(gpu)
            for key in peak:
                peak[key] = max(peak[key], now[key])
            await asyncio.sleep(0.25)

    watcher = asyncio.create_task(watch())
    answers, cases = [], []
    for _ in range(rounds):
        for message, tool, arguments in CASES:
            prompt = [Message("system", SYSTEM_PROMPT + CART), Message("user", message)]
            try:
                answer = await llm.complete(prompt, tools, 90)
            except LLMError as error:
                cases.append({"message": message, "correct": False, "error": str(error)})
                continue
            answers.append(answer)
            made = [(call.name, call.arguments) for call in answer.tool_calls]
            correct = (
                not made
                if tool is None
                else len(made) == 1
                and made[0][0] == tool
                and made[0][1] is not None
                and arguments.items() <= made[0][1].items()
            )
            cases.append(
                {"message": message, "correct": correct, "calls": made,
                 "seconds": round(answer.seconds, 2), "output_tokens": answer.output_tokens}
            )  # fmt: skip
    watcher.cancel()
    seconds = [answer.seconds for answer in answers]
    return {
        "think": think,
        "requests": len(cases),
        "correct_tool_calls": sum(case["correct"] for case in cases),
        "seconds_mean": round(statistics.mean(seconds), 2),
        "seconds_median": round(statistics.median(seconds), 2),
        "seconds_max": round(max(seconds), 2),
        "output_tokens_mean": round(statistics.mean(a.output_tokens for a in answers), 1),
        "output_tokens_per_second": round(
            sum(a.output_tokens for a in answers) / sum(a.output_seconds or 0 for a in answers), 1
        ),
        "prompt_tokens_mean": round(statistics.mean(a.prompt_tokens for a in answers)),
        "gpu_peak_used_mib": peak["used_mib"],
        "gpu_peak_busy_percent": peak["busy_percent"],
        "cases": cases,
    }


async def main() -> None:
    settings = get_agent_settings()
    async with httpx.AsyncClient(timeout=120) as http:

        async def loaded() -> list[dict]:
            return (await http.get(f"{settings.ollama_url}/api/ps")).json()["models"]

        # Unload the model to measure a cold start. Ollama loads it again by itself.
        body = {"model": settings.ollama_model, "keep_alive": 0}
        await http.post(f"{settings.ollama_url}/api/generate", json=body)
        while any(model["name"] == settings.ollama_model for model in await loaded()):
            await asyncio.sleep(0.2)
        await asyncio.sleep(1)
        without_model = gpu()
        started = time.monotonic()
        body = {"model": settings.ollama_model, "options": {"num_ctx": settings.llm_context_tokens},
                "messages": [{"role": "user", "content": "hi"}], "think": False, "stream": False}  # fmt: skip
        await http.post(f"{settings.ollama_url}/api/chat", json=body)
        cold = round(time.monotonic() - started, 2)
        [model] = [m for m in await loaded() if m["name"] == settings.ollama_model]
        runs = [await measure(http, False, 2), await measure(http, True, 1)]
    report = {
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": settings.ollama_model,
        "context_tokens": model["context_length"],
        "part_on_gpu_percent": round(100 * model["size_vram"] / model["size"]),
        "gpu": without_model["name"],
        "gpu_total_mib": without_model["total_mib"],
        "gpu_used_without_model_mib": without_model["used_mib"],
        "first_answer_after_loading_seconds": cold,
        "runs": runs,
    }
    out = ROOT / "evals" / "results" / "benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
