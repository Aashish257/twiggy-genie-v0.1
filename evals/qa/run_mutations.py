"""Do the tests notice when one of the new safety protections is missing?

Each mutant is a scratch copy of the project with one protection removed or weakened. The tests in
tests/test_safety.py must fail for it, or with --new those of Milestone 6. The project itself is not
touched.

    .venv/bin/python evals/qa/run_mutations.py --out FILE.json
    .venv/bin/python evals/qa/run_mutations.py --new --out FILE.json
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = "backend/app/"
MUTANTS = [  # what is missing, file, old text, new text, and perhaps more pairs of old and new
    ("earlier confirmations stay valid if the rules did not change", "services/cart.py", "    cart.version += 1\n    quantities = cart_quantities(session, cart)\n    limits = CartLimits.of(cart).revised(revised", "    quantities = cart_quantities(session, cart)\n    limits = CartLimits.of(cart).revised(revised"),
    ("earlier confirmations stay valid after any change", "services/cart.py", "        cart.version += 1\n        session.flush()", "        session.flush()"),
    ("a refused add_to_cart forgets the allergy", "services/cart.py", "        _keep_if_cart_conflicts(session, profile, cart, change.restrictions)\n", ""),
    ("an allergy without catalog data does not block", "services/cart.py", '"unverified_allergy"', '"unverified_allergy_"'),
    ("dishes that conflict are not taken out", "services/cart.py", "removed = unsafe if remove_conflicts else []", "removed = []"),
    ("restrictions sent with a preview are ignored", "services/orders.py", "    stated = request.restrictions\n", "    stated = None\n"),
    ("catalog allergens are not part of what is confirmed", "services/orders.py", "sorted(i.dish.allergens)", "0"),
    ("placed orders are not checked", "services/safety.py", "placed = orders.conflicting_orders(session, user_id, stated)", "placed = []"),
    ("new food rules are not acted on", "agent/genie.py", "if chat.limits.food != before.food or chat.unsaved:", "if chat.unsaved:"),
    ("rules that could not be saved are forgotten", "agent/genie.py", "if chat.limits.food != before.food or chat.unsaved:", "if chat.limits.food != before.food:"),
    ("the waiting order survives a new rule", "agent/genie.py", "chat.pending, chat.unsaved = None, True", "chat.unsaved = True"),
    ("a failure to save is not reported", "agent/genie.py", '        if check is None:\n            turn.error = "tools_unavailable"\n            return None\n', "        if check is None:\n            check = SafetyCheck(turn.cart or {'items': [], 'limits': {'diet': None, 'allergens': []}, 'restaurant': None}, [], [])\n"),
    ("the second reader is ignored", "agent/genie.py", "        if reading:\n", "        if False:\n"),
    ("a message nobody could read is treated as harmless", "agent/genie.py", "        if reading is None and not (chat.pending and chat.pending.uncertain):", "        if False:"),
    ("the reader needs no quote", "agent/reader.py", "    if not quotes:\n", "    if False:\n"),
    ("the reader may quote what was not said", "agent/reader.py", ' and f" {_letters(quote)} " in said', ""),
    ("an allergy without a name is ignored", "agent/genie.py", "chat.limits = replace(chat.limits, unverified=(UNNAMED_ALLERGY,))", "pass"),
    ("the model may promise that a dish is safe", "agent/genie.py", "not speaks_of_allergens(s, known) and ", ""),
    ("a draft with a promise is streamed", "agent/genie.py", "cls._without_food_claims(text, chat, turn)", "text"),
    ("questions about allergens keep the old confirmation", "agent/genie.py", "        if waited and await self._save_rules(chat, turn, remove=False) is None:\n            return NOT_SAVED\n        avoid = ", "        avoid = "),
    ("the same, and withdrawn questions are not voided either", "agent/genie.py", "        if waited and await self._save_rules(chat, turn, remove=False) is None:\n            return NOT_SAVED\n        avoid = ", "        avoid = ", "            await self._void(chat, turn)\n", "            pass\n"),
    ("a withdrawn question can still be confirmed", "agent/genie.py", "            await self._void(chat, turn)\n", "            pass\n"),
    ("the model may call a full cart empty", "agent/genie.py", 'if turn.cart["items"] and _CLAIMS_EMPTY.search(text):', "if False:"),
    ("insisting is left to the model", "agent/genie.py", "is_yes(turn.message) or _INSISTS.search(normalized(turn.message))", "False"),
    ("a swap leaves the old dish in", "agent/genie.py", "if len(held) == 1 and held[0] in", "if False and held[0] in"),
    ("rules do not end with the order", "agent/limits.py", "return type(self)()", "return self"),
    ("the food rules in the database are not read back", "agent/genie.py", "            allergens=tuple(saved[\"allergens\"]),\n", ""),
    ("unreadable tool calls are not retried", "agent/genie.py", "MAX_MALFORMED_ANSWERS = 2", "MAX_MALFORMED_ANSWERS = 0"),
    ("unreadable tool calls are retried too often", "agent/genie.py", "MAX_MALFORMED_ANSWERS = 2", "MAX_MALFORMED_ANSWERS = 6"),
    ("the health check ignores the database", "main.py", "return JSONResponse({\"status\": \"unavailable\"}, status.HTTP_503_SERVICE_UNAVAILABLE)", "return JSONResponse({\"status\": \"ok\"})"),
    ("large bodies are accepted", "protection.py", "MAX_BODY_BYTES = 64 * 1024", "MAX_BODY_BYTES = 64 * 1024 * 1024"),
    ("no security headers", "protection.py", "headers.setdefault(name, value)", "pass"),
    ("chat messages are not limited", "api/chat.py", "if not rate_limit.chat_messages.allow(str(user_id)):", "if False:"),
    ("one address may try many accounts", "auth/rate_limit.py", "login_addresses = RateLimiter(limit=50,", "login_addresses = RateLimiter(limit=5000,"),
]  # fmt: skip
# Milestone 6: order memory, live tracking, references and reasons, with their own test files
NEW_TESTS = ["tests/test_memory.py", "tests/test_live_orders.py", "tests/test_references.py", "tests/test_agent_units.py", "tests/test_changes.py", "tests/test_planner.py"]
NEW = [
    ("past orders are read without permission", "services/memory.py", "    if not profile.remember_orders:", "    if False:"),
    ("forgotten orders are remembered again", "services/memory.py", "    if profile.remember_from is not None:", "    if False:"),
    ("the memory mixes up users", "services/memory.py", "Order.user_id == user_id, Order.status", "Order.status"),
    ("cancelled orders are remembered", "services/memory.py", 'Order.status != "CANCELLED", ', ""),
    ("the memory can be switched on without asking", "models/user.py", 'remember_orders: Mapped[bool] = mapped_column(server_default="false")', 'remember_orders: Mapped[bool] = mapped_column(server_default="false", default=True)'),
    ("the usual order is placed in the cart without looking at the menu", "agent/genie.py", "        if problem := await self._why_not_usual(chat, turn, order):", "        if problem := None:"),
    ("the live stream shows the orders of others", "services/orders.py", "            Order.user_id == user_id,\n            Order.status.not_in", "            Order.status.not_in"),
    ("the live stream outlives the session", "api/orders.py", "                    read_token(token)  # The stream ends with the session it belongs to.\n", ""),
    ("any number of live streams may be open", "api/orders.py", "if not order_feed.has_room(user_id):", "if False:"),
    ("changes elsewhere are not signalled", "services/orders.py", '    order_feed.changed(user_id)\n    if result.status != "CANCELLED":', '    if result.status != "CANCELLED":'),
    ("the first dish asked about is left to the model", "agent/genie.py", "if before := references.asked_before(turn.message, chat.asked):", "if before := None:"),
    ("the second one is left to the model", "agent/genie.py", "        if one:\n            said, dish = one", "        if False:\n            said, dish = one"),
    ("indirect questions about allergens are left to the model", "agent/food_words.py", "is_question(message) and _ASKS_IF_BAD.search(text)", "False"),
    ("the model may give its own reasons", "agent/genie.py", "            if not reasons.speaks_of_absence(sentence):", "            if True:"),
    ("the model may promise and do nothing", "agent/genie.py", '        return "changed_cart" not in turn.done and reasons.only_promises(text)', "        return False"),
    ("the model may talk about its instructions", "agent/genie.py", "_amounts(s) <= allowed and not reasons.speaks_of_itself(s)", "_amounts(s) <= allowed"),
    ("ok alone is a yes", "agent/consent.py", 'rf"(?:{_POLITE} )*{_REAL}(?:', 'rf"(?:{_POLITE} )*(?:{_REAL}|{_POLITE})(?:'),
    ("anything after yes I know is a yes", "agent/consent.py", '(?: (?:budget|limit|2000|2 000))?)?)"', '(?: (?:budget|limit|2000|2 000))?)?(?: .*)?)"'),
    ("every counted quote is taken for an order", "agent/genie.py", "if reading and reading.maybe_ordered and await self._are_dishes(turn, reading.maybe_ordered):", "if reading and reading.maybe_ordered:"),
    ("an order for crab is taken for an allergy", "agent/genie.py", "if reading and reading.maybe_ordered and await self._are_dishes(turn, reading.maybe_ordered):", "if False:"),
    ("the model answers requests to drop the diet", "agent/genie.py", "if _DROPS_RULE.search(said) and (", "if False and ("),
    ("a food rule alone lets the model fill the cart", "agent/genie.py", "if turn.only_rules and not named", "if False and not named"),
    ("half of an order for two dishes is shown", "agent/genie.py", '(lost := self._left_out(turn)):', "(lost := []):"),
    ("a dish that was given up stays", "agent/genie.py", " or self._gives_up(turn)", ""),
    ("the choice for the user goes over the limit", "agent/genie.py", "if limits.max_total is None or total <= limits.max_total:", "if True:"),
    ("an unexplained amount is no limit", "agent/limits.py", "limits = limits._with_loose_amount(text, known)", "pass"),
    ("a price from the screen is taken for a limit", "agent/limits.py", "amount in known | {self.max_total, self.max_price}", "False"),
    ("six portions are chosen by the price of one", "agent/genie.py", 'if dish["price"] * count <= turn.max_total]', "if True]"),
    ("the model may narrow the diet", "agent/genie.py", '            arguments.pop("diet", None)\n', "            pass\n"),
    ("the name of a dish is a diet", "agent/reader.py", "elif diet and not any(_SAYS_DIET.search(quote) for quote in spelled):", "elif False:"),
    ("the cheapest of all dishes, not of the named ones", "agent/genie.py", "pool = [] if elsewhere else named or chat.offered", "pool = chat.offered"),
    ("alternatives go into the cart unasked", "agent/genie.py", "if adds and turn.offered_alternatives and not named", "if False and not named"),
    ("the model may call alternatives what it likes", "agent/genie.py", "if turn.offered_alternatives and turn.missing:", "if False:"),
    ("a partial swap goes on without the other dish", "agent/genie.py", "if part.swapped and not new:", "if False:"),
    ("Hindi ways to say an allergy are not read", "agent/food_words.py", "(?:chal\\w*|kha\\w*|le (?:sak|pa)", "(?:xx|yy (?:sak|pa)"),
    ("the plan may add a dish that the user did not name", "agent/genie.py", "            if not words or not set(words) & spoken:", "            if not words:"),
    ("a refused plan is carried out in part", "agent/genie.py", "            for dish_id in now.keys() - before.keys():", "            for dish_id in ():"),
    ("the plan is used for questions", "agent/genie.py", "if not items or is_question(turn.message) or turn.limits_changed", "if not items or turn.limits_changed"),
    ("the model may drop a food rule against the user's words", "agent/genie.py", "        if _AVOIDS.search(said) or touches_food_safety(turn.message):", "        if False:"),
    ("an unclear answer drops a food rule", "agent/planner.py", 'return json.loads(answer).get("must_not_eat") is False', 'return json.loads(answer).get("must_not_eat") is not True'),
    ("any words after a yes are harmless", "agent/consent.py", "|{_HARMLESS}))*", r"|{_HARMLESS}|\w+))*"),
    ("the model may guess about refunds", "agent/genie.py", "        for words, answer in _NO_INFORMATION:", "        for words, answer in ():"),
    ("a food that is off limits in Hindi is not read", "agent/food_words.py", "(?:band|bandh)(?= ", "(?:xx)(?= "),
    ("nobody is asked about a food that was not understood", "agent/genie.py", "            await self._ask_about_foods(chat, turn)", "            pass"),
    ("the model answers whether a dish fits", "agent/genie.py", "            about = about or restricted", "            pass"),
    ("a vegan month leaves dairy in", "agent/food_words.py", "options?|january|month", "options?"),
    ("the first of two numbers is taken", "agent/changes.py", ")}) > 1:\n        return None", ")}) > 99:\n        return None"),
    ("any means the first of the last list", "agent/genie.py", "            and not {*turn.names.dishes_in(turn.message)} - {chat.offered[0]", "            and not set() - {chat.offered[0]"),
    ("the model invents a conflict with the diet", "agent/genie.py", "and not (eats_all and _MISFIT", "and not (False and _MISFIT"),
    ("a new limit hides the new quantity", "agent/changes.py", '    text = _NEW_LIMIT.sub("", text)', "    text = text"),
]  # fmt: skip


# Milestone 7.2: diets in all languages, unclear rules, and the limits and failures of the cloud model
DIET_TESTS = ["tests/test_diets.py", "tests/test_cloud.py"]
DIETS = [
    ("the code itself does not read diets", "agent/limits.py", "limits = limits.with_rules(said.diet, said.allergens,", "limits = limits.with_rules(None, said.allergens,"),
    ("allergies in Indian scripts are left to the model", "agent/limits.py", "with_rules(said.diet, said.allergens,", "with_rules(said.diet, set(),"),
    ("halal in another script is ignored", "agent/limits.py", '{"halal"} if said.halal else set()', "set()"),
    ("an unclear diet is ignored", "agent/limits.py", "return limits.with_unclear_diet() if said.unclear else limits", "return limits"),
    ("a diet quoted in another script is dropped", "agent/reader.py", "spelled = [_letters(romanised(quote)) for quote in exact]", "spelled = quotes"),
    ("a diet the code cannot verify is dropped silently", "agent/reader.py", 'unclear = data.get("reason") in ("belief", "health") and any(map(_foreign, exact))', "unclear = False"),
    ("a dish is a diet if the model says so", "agent/reader.py", "    if all(_VEG_DISH.search(quote) for quote in spelled):", "    if False:"),
    ("a yes settles an unclear diet", "agent/diet_words.py", '    return "?" not in words and not refused and _SAYS_NONE.search(text) is not None', "    return True"),
    ("a refused food counts as no rule", "agent/diet_words.py", '"?" not in words and not refused and', '"?" not in words and'),
    ("an answer to another question settles it", "services/cart.py", "    if clarified:\n", "    if True:\n"),
    ("the answer never settles it", "services/cart.py", "    if clarified:\n", "    if False:\n"),
    ("an unclear diet names an open allergy", "services/cart.py", "- {UNNAMED_ALLERGY, UNCLEAR_DIET, UNNAMED_RULE}:", "- {UNNAMED_ALLERGY}:"),
    ("naming the allergy settles the diet too", "agent/genie.py", "            ).without(UNNAMED_ALLERGY)", "            ).without(UNNAMED_ALLERGY).without(UNCLEAR_DIET)"),
    ("an unnamed allergy in another script is ignored", "agent/genie.py", "                or said.unnamed\n", ""),
    ("an open question does not block the cart", "services/cart.py", "    if limits.unverified and items:", "    if False:"),
    ("a new diet does not void a confirmation", "services/cart.py", "        cart.version += 1\n        session.flush()", "        session.flush()"),
    ("a new diet in the profile does not void one", "services/orders.py", "        or confirmation.profile_version != profile.version\n", ""),
    ("the diet is not checked", "guardrails/food.py", 'reasons.append("conflicts_with_diet")', "pass"),
    ("restrictions without a name are ignored", "agent/limits.py", "if said.unnamed_rule and limits.food == self.food:", "if False:"),
    ("naming the restriction does not end the question", "agent/genie.py", "if diet or named_now or chat.limits.diet != before.diet or", "if diet or"),
    ("any message ends the question about restrictions", "agent/genie.py", "if diet or named_now or chat.limits.diet != before.diet or", "if True or"),
    ("any food is taken for excluded by the diet", "agent/diet_words.py", "return diet is not None and bool(words) and words <= out", "return True"),
    ("a food to avoid is dropped with a dish that is taken out", "agent/genie.py", """    return f" {name} " not in f" {re.sub(out, ' ', text)} \"""", "    return True"),
    ("foods the menus cannot answer are left to the model", "agent/limits.py", "said.unverified | (", "(") ,
    ("negated diets count", "agent/diet_words.py", "if about_a_dish or after in _NOT or before in", "if about_a_dish or before in"),
    ("questions about a dish are diets", "agent/diet_words.py", "if about_a_dish or after in", "if after in"),
    ("Tamil non-veg is read as veg", "agent/diet_words.py", '    text = _TAMIL_NONVEG.sub(" nonveg ", text)\n', ""),
    ("the ambiguous Tamil words are read as veg", "agent/diet_words.py", '        diets.discard("veg")', "        pass"),
    ("no limit of requests in a minute", "agent/cloud_limits.py", "len(self._recent) < self._per_minute and", "True and"),
    ("no limit of tokens in a minute", "agent/cloud_limits.py", "total + tokens <= self._tokens", "True"),
    ("no limit of requests in a day", "agent/cloud_limits.py", "                if used >= self._per_day:\n                    raise", "                if False:\n                    raise"),
    ("a lost count starts from zero", "agent/cloud_limits.py", '                    raise LimitReached("the count of today\'s requests cannot be read") from None', "                    used = 0"),
    ("a used up day is asked again", "agent/cloud_limits.py", "if self._closed_day == today:", "if False:"),
    ("Retry-After is ignored", "agent/providers.py", "pause = error.wait if error.wait is not None else 4.0 * 2**attempt", "pause = 0"),
    ("a busy provider is asked without end", "agent/providers.py", "MAX_TRIES = 3", "MAX_TRIES = 30"),
    ("a provider that hangs leaves no time", "agent/llm.py", "                remaining /= 2", "                pass"),
    ("the next provider is never asked", "agent/llm.py", "                error = failure", "                raise"),
    ("reasoning is not limited", "agent/providers.py", '            body["reasoning_effort"] = self._effort', "            pass"),
    ("Gemini gets no schema", "agent/providers.py", 'if self.name == "gemini"\n                else', 'if False\n                else'),
    ("the page does not say who reads the messages", "config.py", 'if name != "ollama"]', 'if name == "x"]'),
]  # fmt: skip


def test(mutant: tuple[str, ...]) -> dict:
    name, file, *texts = mutant
    tests = DIET_TESTS if mutant in DIETS or name.endswith("the diet tests") else NEW_TESTS if mutant in NEW or name.endswith("the new tests") else ["tests/test_safety.py"]
    changes = list(zip(texts[::2], texts[1::2], strict=True))
    with tempfile.TemporaryDirectory(prefix="mutant-") as folder:
        copy = Path(folder)
        for part in ("backend", "tests", "evals"):
            shutil.copytree(ROOT / part, copy / part, ignore=shutil.ignore_patterns("__pycache__", "results*"))
        for part in ("data", ".venv", ".env"):
            (copy / part).symlink_to(ROOT / part)
        shutil.copy(ROOT / "pytest.ini", copy)
        path = copy / APP / file
        text = path.read_text()
        for old, new in changes:
            if old not in text:
                return {"missing": name, "file": file, "result": "not applied"}
            text = text.replace(old, new) if old else text
        path.write_text(text)
        run = subprocess.run(
            [str(copy / ".venv/bin/python"), "-B", "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *tests],
            cwd=copy, capture_output=True, text=True, timeout=240, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        )  # fmt: skip
    failed = [line.split(" - ")[0][7:] for line in run.stdout.splitlines() if line.startswith("FAILED")]
    crashed = run.returncode not in (0, 1)
    result = "survived" if run.returncode == 0 else "error" if crashed or not failed else "noticed"
    return {"missing": name, "file": file, "result": result, "by": failed, "output": run.stdout[-600:] if result == "error" else ""}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--only", type=int, nargs="*")
    parser.add_argument("--new", action="store_true", help="only the protections of Milestone 6")
    parser.add_argument("--diets", action="store_true", help="only the protections of Milestone 7.2")
    options = parser.parse_args()
    chosen = [("none: the unchanged project must pass", "main.py", "", "")]
    if options.diets:
        chosen = [("none: the unchanged project must pass the diet tests", "main.py", "", "")]
        chosen += [m for i, m in enumerate(DIETS) if not options.only or i in options.only]
    elif options.new:
        chosen = [("none: the unchanged project must pass the new tests", "main.py", "", ""), *NEW]
    else:
        chosen += [m for i, m in enumerate(MUTANTS) if not options.only or i in options.only]
    # The first row changes nothing, so "survived" is the right result there.
    results = []
    with ThreadPoolExecutor(8) as pool:
        for result in pool.map(test, chosen):
            results.append(result)
            print(result["result"], "|", result["missing"], "|", *result.get("by", []), result.get("output", ""), flush=True)
    mutants = [r for r in results if not r["missing"].startswith("none")]
    summary = {"mutants": len(mutants), "noticed": sum(r["result"] == "noticed" for r in mutants)}
    print(summary)
    if options.out:
        options.out.write_text(json.dumps(summary | {"results": results}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    sys.exit(main())
