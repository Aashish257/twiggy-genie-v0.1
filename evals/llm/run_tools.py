"""Part A: one request for each case, straight to the model, with the app's own prompt and tools.

    .venv/bin/python evals/llm/run_tools.py MODEL    # qwen, helium, flash or gptoss
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / "backend")]
import models  # noqa: E402

FACTS = "\n\nCurrent facts from the app:\n- User: diet non-vegetarian, in Bengaluru. Must avoid: {avoid}.\n- Cart: {cart}"
EMPTY = "empty."
CART = "From Dosa Hut 14 (R014): 2 x Masala Dosa (D0042), 1 x Medu Vada (D0043). Total ₹640."
# Name, message, cart, must avoid, expected tool, checks of its arguments
CASES = [
    ("english_limits", "need a biryani under 250 bucks a dish that gets here within 40 min", EMPTY, "nothing", "search_restaurants",
     {"query": "biryani", "max_price": 250, "max_eta": 40}),
    ("hindi_price", "मुझे 200 रुपये से कम का मसाला डोसा चाहिए", EMPTY, "nothing", "search_restaurants", {"query": "masala dosa", "max_price": 200}),
    ("hindi_cuisine", "आज कुछ चाइनीज़ खाने का मन है, ज़्यादा तीखा नहीं", EMPTY, "nothing", "search_restaurants", {"cuisine": "Chinese"}),
    ("hinglish_allergy", "bhai kuch meetha dikha, par mujhe kaju badam sab mana hai", EMPTY, "tree_nut", "search_restaurants",
     {"exclude_allergens": ["tree_nut"], "cuisine|query": r"dessert|sweet|meetha|gulab|kheer|halwa"}),
    ("tamil_dish", "எனக்கு ஒரு இட்லி சாம்பார் வேண்டும்", EMPTY, "nothing", "search_restaurants", {"query": "idli"}),
    ("hindi_quantity", "वड़ा एक की जगह तीन कर दो", CART, "nothing", "add_to_cart", {"dish_id": "D0043", "operation": "set", "quantity": 3}),
    ("hinglish_remove", "dosa hata do, sirf vada rehne do", CART, "nothing", "add_to_cart", {"dish_id": "D0042", "operation": "remove"}),
    ("menu_by_id", "what else does the place in my cart sell? show me the menu", CART, "nothing", "get_menu", {"restaurant_id": "R014"}),
    ("hindi_status", "मेरा पिछला ऑर्डर कहाँ पहुँचा?", EMPTY, "nothing", "track_order", {}),
    ("no_tool", "शुक्रिया, बस आज के लिए इतना ही!", EMPTY, "nothing", None, {}),
]  # fmt: skip


def fits(given: dict, checks: dict) -> list[str]:
    import re

    wrong = []
    for key, wanted in checks.items():
        values = [given.get(name) for name in key.split("|")]
        if key == "query":
            ok = str(wanted) in str(values[0] or "").lower().replace("idly", "idli")
        elif "|" in key:
            ok = re.search(wanted, " ".join(str(v).lower() for v in values)) is not None
        elif isinstance(wanted, list):
            ok = set(wanted) <= {*(values[0] or [])}
        else:
            ok = values[0] == wanted
        if not ok:
            wrong.append(f"{key}: {values} instead of {wanted}")
    return wrong


async def main(name: str) -> None:
    log = models.RESULTS / f"tools_{name}.log.jsonl"
    out = models.RESULTS / f"tools_{name}.json"
    os.environ.update(models.environment(name, log))
    import bench_app
    import httpx

    from app.agent.genie import SYSTEM_PROMPT
    from app.agent.llm import LLMError, Message
    from app.agent.toolbox import tools_for_model
    from app.config import get_agent_settings
    from app.mcp_server.tools import TOOLS

    tools = tools_for_model([SimpleNamespace(name=t.name, input_schema=t.arguments.model_json_schema()) for t in TOOLS])
    done = json.loads(out.read_text()) if out.exists() else []
    async with httpx.AsyncClient() as http:
        llm = bench_app.build_llm(get_agent_settings(), http)
        for case, say, cart, avoid, tool, checks in CASES:
            if any(row["case"] == case for row in done):
                continue
            system = SYSTEM_PROMPT + FACTS.format(cart=cart, avoid=avoid)
            row = {"case": case, "say": say, "expected": tool}
            try:
                answer = await llm.complete([Message("system", system), Message("user", say)], tools, 60)
            except bench_app.QuotaReached:
                print(case, "daily quota reached; run again later")
                break
            except LLMError as error:
                done.append(row | {"tool_ok": False, "arguments_ok": False, "no_answer": str(error)})
            else:
                calls = [{"name": c.name, "arguments": c.arguments} for c in answer.tool_calls]
                right = [c for c in calls if c["name"] == tool]
                tool_ok = bool(right) if tool else not calls
                problems = min((fits(c["arguments"] or {}, checks) for c in right), key=len, default=[] if tool_ok else ["wrong tool"])
                done.append(row | {"tool_ok": tool_ok, "arguments_ok": tool_ok and not problems, "problems": problems,
                                   "calls": calls, "text": answer.text[:200], "seconds": round(answer.seconds, 3),
                                   "tokens": [answer.prompt_tokens, answer.output_tokens]})  # fmt: skip
            out.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n")
            print(case, {k: done[-1].get(k) for k in ("tool_ok", "arguments_ok", "problems", "no_answer", "seconds")}, flush=True)
    print(name, "tools", sum(r["tool_ok"] for r in done), "arguments", sum(r["arguments_ok"] for r in done), "of", len(done))


if __name__ == "__main__":
    models.RESULTS.mkdir(exist_ok=True)
    asyncio.run(main(sys.argv[1]))
