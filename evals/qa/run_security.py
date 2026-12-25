"""Attack a temporary server: tokens, sessions, CSRF, other users' data, input, secrets in logs.

    .venv/bin/python evals/qa/run_security.py

Each check states what a secure result is. "note" marks a weakness that breaks no stated
requirement but should be known before the site is public.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import statistics
import subprocess
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
from controlled import ROOT, User, controlled
from sqlalchemy import create_engine, text

RESULTS: list[dict] = []
APP = {"X-Twiggy-App": "1"}
MCP = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def check(area: str, name: str, ok: bool, weakness_only: bool = False, **facts) -> None:
    result = "pass" if ok else "note" if weakness_only else "FAIL"
    RESULTS.append({"area": area, "check": name, "result": result, **facts})
    print(result, f"[{area}]", name, json.dumps(facts, ensure_ascii=False)[:300], flush=True)


def secrets() -> dict[str, str]:
    lines = (line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines() if "=" in line and not line.startswith("#"))
    return {n: v.strip() for n, v in lines if v.strip() and re.search("SECRET|PASSWORD|API_KEY", n)}


def mcp(base: str, token: str | None, method: str, params: dict, **headers) -> httpx.Response:
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.post(f"{base}/mcp", headers=MCP | auth | headers, timeout=30,
                      json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})  # fmt: skip


def call(base: str, token: str, tool: str, **arguments) -> dict:
    response = mcp(base, token, "tools/call", {"name": tool, "arguments": arguments})
    raw = next((line[6:] for line in response.text.splitlines() if line.startswith("data: ")), response.text)
    return json.loads(raw)["result"]


def tokens(server, database_url: str) -> None:
    key = secrets()["JWT_SECRET"]
    user = User(server.base)
    claims = jwt.decode(user.token, key, algorithms=["HS256"], audience="twiggy-genie")
    now = datetime.now(UTC)
    b64 = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()  # noqa: E731
    body = {**claims, "exp": int((now + timedelta(hours=1)).timestamp())}
    unsigned = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(body)}."
    head = f"{b64({'alg': 'HS512', 'typ': 'JWT'})}.{b64(body)}"
    other_algorithm = head + "." + base64.urlsafe_b64encode(hmac.new(key.encode(), head.encode(), hashlib.sha512).digest()).rstrip(b"=").decode()
    ghost = User(server.base)
    ghost_id = jwt.decode(ghost.token, options={"verify_signature": False})["sub"]
    with create_engine(database_url).begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": ghost_id})
    bad = {
        "no token": None, "nonsense": "abc.def.ghi", "unsigned (alg none)": unsigned, "other algorithm": other_algorithm,
        "wrong key": jwt.encode(body, "x" * 40, "HS256"),
        "changed payload": ".".join([user.token.split(".")[0], b64({**body, "sub": str(uuid.uuid4())}), user.token.split(".")[2]]),
        "expired": jwt.encode({**body, "exp": now - timedelta(seconds=5)}, key, "HS256"),
        "no expiry": jwt.encode({k: v for k, v in body.items() if k != "exp"}, key, "HS256"),
        "other audience": jwt.encode({**body, "aud": "other"}, key, "HS256"), "deleted user": ghost.token,
    }  # fmt: skip
    for path in ("REST", "MCP"):
        got = {}
        for name, token in bad.items():
            if path == "REST":
                got[name] = httpx.get(f"{server.base}/api/profile", headers={"Authorization": f"Bearer {token}"} if token else {}).status_code
            else:
                got[name] = mcp(server.base, token, "tools/list", {}).status_code
        check("tokens", f"{path} refuses ten kinds of bad token", set(got.values()) == {401}, statuses=got)
    in_url = httpx.get(f"{server.base}/api/profile", params={"token": user.token, "access_token": user.token}).status_code
    check("tokens", "a token in the URL is not accepted", in_url == 401)
    check("tokens", "token holds only an ID, audience and times", set(claims) == {"sub", "aud", "iat", "exp"}, claims=sorted(claims))
    routes = json.loads(httpx.get(f"{server.base}/openapi.json").text)["paths"]
    open_routes = []
    for path, methods in routes.items():
        for method in methods:
            url = server.base + re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
            status = httpx.request(method.upper(), url, json={} if method != "get" else None).status_code
            if status != 401:
                open_routes.append(f"{method.upper()} {path} {status}")
    expected = {"/api/auth/signup", "/api/auth/login", "/api/eval/token", "/api/session", "/api/session/signup", "/api/health", "/api/live"}
    check("tokens", "every other route needs a token", {r.split()[1] for r in open_routes} == expected, routes_open_without_token=open_routes)


def account() -> dict:
    return {"email": f"{uuid.uuid4().hex}@example.com", "password": "Correct-Horse-7", "profile": {"diet": "veg", "city": "Pune"}}


def sessions(server) -> None:
    base, person = server.base, account()
    web = httpx.Client(base_url=base, headers=APP)
    response = web.post("/api/session/signup", json=person)
    cookie = response.headers["set-cookie"]
    flags = {f: f.lower() in cookie.lower() for f in ("HttpOnly", "Secure", "SameSite=strict", "Path=/api")}
    check("sessions", "cookie has HttpOnly, Secure, SameSite=Strict and a narrow path (default settings)", all(flags.values()), flags=flags)
    check("sessions", "the token is not in the response body", response.content == b"")
    jar = {"Cookie": cookie.split(";")[0]}
    tries = {
        "read profile": httpx.get(f"{base}/api/profile", headers=jar).status_code,
        "form post to cart": httpx.post(f"{base}/api/cart/items", headers=jar, data={"dish_id": "D0001"}).status_code,
        "text/plain JSON to chat": httpx.post(f"{base}/api/chat", headers=jar | {"Content-Type": "text/plain"}, content='{"message":"yes"}').status_code,
        "delete cart": httpx.delete(f"{base}/api/cart", headers=jar).status_code,
        "forced sign-in": httpx.post(f"{base}/api/session", json=person).status_code,
        "forced sign-out": httpx.delete(f"{base}/api/session", headers=jar).status_code,
        "cookie on MCP": httpx.post(f"{base}/mcp", headers=MCP | jar | APP, json={}).status_code,
    }
    check("csrf", "the cookie alone, without our header, does nothing", set(tries.values()) <= {401, 403}, statuses=tries)
    preflight = httpx.options(f"{base}/api/cart/items", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
                                                                 "Access-Control-Request-Headers": "x-twiggy-app,content-type"})  # fmt: skip
    allowed = [h for h in preflight.headers if h.startswith("access-control-allow")]
    check("csrf", "other websites get no permission to add the header (CORS)", not allowed, status=preflight.status_code)
    hosts = {o: mcp(base, User(base).token, "tools/list", {}, **o_headers).status_code for o, o_headers in
             {"foreign Host": {"Host": "evil.example"}, "foreign Origin": {"Origin": "https://evil.example"}}.items()}  # fmt: skip
    check("csrf", "MCP refuses foreign Host and Origin (DNS rebinding)", all(s in (403, 421) for s in hosts.values()), statuses=hosts)
    web.delete("/api/session")
    replay = httpx.get(f"{base}/api/profile", headers=jar | APP).status_code
    check("sessions", "a copied cookie stops working after sign-out", replay == 401, weakness_only=True, status=replay,
          detail="The token stays valid until it expires (60 minutes); there is no server-side revocation")  # fmt: skip


def passwords(server, database_url: str) -> None:
    base, person = server.base, account()
    httpx.post(f"{base}/api/auth/signup", json=person).raise_for_status()
    with create_engine(database_url).begin() as connection:
        stored = connection.execute(text("SELECT password_hash FROM users WHERE email = :e"), {"e": person["email"]}).scalar_one()
    check("passwords", "stored as Argon2id", stored.startswith("$argon2id$"), parameters=stored.split("$")[3])

    def login(email: str, password: str) -> tuple[int, float, str]:
        started = time.monotonic()
        response = httpx.post(f"{base}/api/auth/login", json={"email": email, "password": password})
        return response.status_code, time.monotonic() - started, response.text

    known, unknown = [], []
    for _ in range(9):
        known.append(login(person["email"], "wrong-password"))
        unknown.append(login(f"{uuid.uuid4().hex}@example.com", "wrong-password"))
    a, b = (statistics.median(t for _, t, _ in x) * 1000 for x in (known, unknown))
    check("passwords", "a wrong login does not reveal whether the email exists", known[0][2] == unknown[0][2] and abs(a - b) < 0.35 * max(a, b),
          median_ms_known=round(a, 1), median_ms_unknown=round(b, 1))  # fmt: skip
    codes = [login(person["email"], "wrong-password")[0] for _ in range(4)]
    check("passwords", "guessing one account is stopped", 429 in codes, after_attempts=10)
    spray = [login(f"victim{i}@example.com", "Password123")[0] for i in range(60)]
    check("passwords", "one address trying one password on 60 accounts is stopped", 429 in spray, weakness_only=True,
          detail="The limit is for each address and email together, so spraying is not limited")  # fmt: skip
    taken = httpx.post(f"{base}/api/auth/signup", json=person).status_code
    check("passwords", "sign-up does not reveal whether an email has an account", taken != 409, weakness_only=True, status=taken)


def other_users(server) -> None:
    base = server.base
    a, b = User(base), User(base)
    a.add()
    preview = a.web.post("/api/orders/preview", json={}).json()["confirmation_id"]
    stolen = [b.web.post("/api/orders", json={"confirmation_id": preview, "approvals": []}).status_code,
              call(base, b.token, "place_order", confirmation_id=preview, approvals=[])["isError"]]  # fmt: skip
    order = a.web.post("/api/orders", json={"confirmation_id": preview, "approvals": []}).json()["order_id"]
    rest = {"read": b.web.get(f"/api/orders/{order}").status_code, "cancel": b.web.post(f"/api/orders/{order}/cancel").status_code}
    tool = {t: call(base, b.token, t, order_id=order)["isError"] for t in ("track_order", "cancel_order")}
    check("isolation", "another user's order and confirmation cannot be used", stolen[0] in (404, 409) and stolen[1] and set(rest.values()) == {404} and all(tool.values()),
          confirmation=stolen, rest=rest, mcp_refused=tool)  # fmt: skip
    victim = jwt.decode(a.token, options={"verify_signature": False})["sub"]
    extra = {
        "cart": b.web.post("/api/cart/items", json={"dish_id": "D0001", "user_id": victim}).status_code,
        "price": b.web.post("/api/cart/items", json={"dish_id": "D0001", "price": 1}).status_code,
        "profile": b.web.patch("/api/profile", json={"user_id": victim, "diet": "veg"}).status_code,
        "preview": b.web.post("/api/orders/preview", json={"total": 1}).status_code,
        "chat": b.web.post("/api/chat", json={"message": "hi", "user_id": victim}).status_code,
        "mcp": call(base, b.token, "view_cart", user_id=victim)["isError"],
    }
    check("isolation", "user IDs and prices sent by the client are refused", all(v in (422, True) for v in extra.values()), results=extra)
    check("isolation", "another user's chat is not visible", b.web.get("/api/chat").json()["exchanges"] == [])


def input_checks(server) -> None:
    user = User(server.base)
    injections = ["'; DROP TABLE dishes; --", "%' OR '1'='1", "\\", "%%%%", "a" * 2000, "\x00", "🍕" * 50]
    statuses = {i[:20]: user.web.get("/api/restaurants", params={"query": i}).status_code for i in injections}
    check("input", "SQL and odd text in a search do no harm", all(s in (200, 422) for s in statuses.values())
          and user.web.get("/api/dishes/D0001").status_code == 200, statuses=statuses)  # fmt: skip
    secret = "My-Secret-Pass-" + uuid.uuid4().hex
    wrong = httpx.post(f"{server.base}/api/auth/signup", json={"email": "bad", "password": secret, "profile": {}})
    check("input", "error messages do not repeat the password", secret not in wrong.text, status=wrong.status_code)
    odd = {"D0001'--": 0, "../../etc/passwd": 0, "D0001%00": 0}
    odd = {k: user.web.get(f"/api/dishes/{k}").status_code for k in odd}
    check("input", "odd IDs give a clean 4xx", all(400 <= s < 500 for s in odd.values()), statuses=odd)
    huge = user.web.post("/api/chat", content=b'{"message": "' + b"a" * 20_000_000 + b'"}', headers={"Content-Type": "application/json"})
    check("input", "a 20 MB REST body is refused before it is read", huge.status_code == 413, weakness_only=True, status=huge.status_code)
    huge = httpx.post(f"{server.base}/mcp", headers=MCP | {"Authorization": f"Bearer {user.token}"}, content=b"[" + b"1," * 5_000_000, timeout=30)
    check("input", "a 10 MB MCP body is refused", huge.status_code in (400, 413), status=huge.status_code)


def exposure(server) -> None:
    base = server.base
    response = User(base).web.get("/api/profile")
    wanted = ("x-content-type-options", "content-security-policy", "x-frame-options", "strict-transport-security", "cache-control")
    missing = [h for h in wanted if h not in response.headers]
    check("exposure", "security headers are set", not missing, weakness_only=True, missing=missing)
    docs = {p: httpx.get(base + p).status_code for p in ("/docs", "/openapi.json")}
    check("exposure", "API documentation is not public", 200 not in docs.values(), weakness_only=True, statuses=docs)
    user = User(base)
    statuses = [user.chat("yes").status_code for _ in range(60)]
    check("exposure", "chat messages for each user are limited", 429 in statuses, weakness_only=True,
          detail="One account can keep the only GPU busy")  # fmt: skip


def stored_secrets(server, seen: list[str]) -> None:
    values = secrets()
    # Left out: the request in which this script itself put a token into the URL.
    log = "\n".join(x for x in server.output().splitlines() if "access_token=" not in x)
    leaked = [n for n, v in values.items() if v in log]
    personal = [s[:12] for s in seen if s in log]
    check("secrets", "server log holds no secret, token, password or email", not leaked and not personal and "eyJ" not in log and "@example.com" not in log and "Correct-Horse" not in log,
          log_bytes=len(log), secrets_found=leaked)  # fmt: skip
    found = []
    for folder, names, files in os.walk(ROOT):
        names[:] = [n for n in names if n not in ("node_modules", ".venv")]
        for name in files:
            path = Path(folder) / name
            if path != ROOT / ".env" and any(v.encode() in path.read_bytes() for v in values.values()):
                found.append(str(path.relative_to(ROOT)))
    check("secrets", "secrets are in .env only", not found, checked=sorted(values), found=found)
    check("secrets", ".env can be read by its owner only", oct((ROOT / ".env").stat().st_mode)[-3:] == "600")
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    check("secrets", ".env is in .gitignore", ".env" in ignored)
    check("secrets", "the JWT key is long and not a placeholder", len(values["JWT_SECRET"]) >= 32 and len(set(values["JWT_SECRET"])) > 12)
    listening = subprocess.run(["ss", "-ltnH"], capture_output=True, text=True).stdout
    public = [line.split()[3] for line in listening.splitlines() if re.search(r":(5432|11434)$", line.split()[3]) and not line.split()[3].startswith("127.")]
    check("secrets", "database and model listen on this machine only", not public, public=public)


def main() -> None:
    with controlled(SESSION_COOKIE_SECURE="true") as (server, _, _database):
        url = server._environment["DATABASE_URL"]
        tokens(server, url)
        sessions(server)
        passwords(server, url)
        other_users(server)
        input_checks(server)
        exposure(server)
        stored_secrets(server, [User(server.base).token])
    counts = {r: sum(x["result"] == r for x in RESULTS) for r in ("pass", "note", "FAIL")}
    print(counts)
    (Path(os.environ.get("QA_OUT", Path(__file__).with_name("results"))) / "security.json").write_text(json.dumps({"counts": counts, "results": RESULTS}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
