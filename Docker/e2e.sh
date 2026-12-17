#!/usr/bin/env bash
# End-to-end smoke test against a running compose stack, through the web app's BFF (what a browser does).
#
#   make e2e                      # or: Docker/e2e.sh
#   E2E_LLM=1 make e2e            # also generate with every prompting mode (needs the LLM endpoint:
#                                 # on the KIT network, or the local-llm profile)
#
# Steps: web health -> capabilities/datasets -> register -> admin login + authorize -> user login -> item ->
# lexical search (with leak exclusion) -> evaluate (syntax + heuristics) -> [generation modes] -> save
# generation + evaluation -> feedback -> Data listings -> anonymous save refused -> admin listings ->
# cleanup (the test user is deleted) -> logout. Prints a pass/fail table; exit code 1 if a step failed.
#
# Environment:
#   E2E_BASE_URL        web app URL (default http://localhost:${WEB_PORT:-3000})
#   E2E_ADMIN_USERNAME  admin credentials (default: ADMIN_USERNAME / ADMIN_PASSWORD from the environment,
#   E2E_ADMIN_PASSWORD  else from E2E_ENV_FILE, default ./.env; read, never printed)
#   E2E_LLM=1           run the generation steps (default off)
#   E2E_MODEL           generation model id (default qwen3.5-9b, host E2E_MODEL_HOST=llamacpp)
#   E2E_INDEX_WAIT      seconds to wait for the search index (default 300)
#   E2E_KEEP=1          keep the test user and its data
# Needs python3 (standard library only). Secrets (passwords, session tokens) are never printed.
# Each run makes 3 auth calls (register + 2 logins): with RATE_LIMIT_AUTH=10/minute, wait a minute between
# repeated runs if a login step reports HTTP 429.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -I - "$@" <<'PY'
import http.cookiejar
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

WEB_PORT = os.environ.get("WEB_PORT", "3000")
BASE = os.environ.get("E2E_BASE_URL", f"http://localhost:{WEB_PORT}").rstrip("/")
LLM = os.environ.get("E2E_LLM") == "1"
MODEL = {"host": os.environ.get("E2E_MODEL_HOST", "llamacpp"), "model": os.environ.get("E2E_MODEL", "qwen3.5-9b")}
INDEX_WAIT = float(os.environ.get("E2E_INDEX_WAIT", "300"))
KEEP = os.environ.get("E2E_KEEP") == "1"
DIAGRAM = "@startuml\n[Shop] -- Catalog_I\n[Catalog] -( Catalog_I\n@enduml"


def admin_credentials():
    user, password = os.environ.get("E2E_ADMIN_USERNAME"), os.environ.get("E2E_ADMIN_PASSWORD")
    if user and password:
        return user, password
    user, password = os.environ.get("ADMIN_USERNAME"), os.environ.get("ADMIN_PASSWORD")
    if user and password:
        return user, password
    values = {}
    path = os.environ.get("E2E_ENV_FILE", ".env")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                key, sep, value = line.strip().partition("=")
                if sep and key in ("ADMIN_USERNAME", "ADMIN_PASSWORD"):
                    values[key] = value.strip().strip("'\"")
    return values.get("ADMIN_USERNAME") or "admin", values.get("ADMIN_PASSWORD")


class BrowserCookiePolicy(http.cookiejar.DefaultCookiePolicy):
    """Like a browser, sends Secure cookies to http://localhost (a secure context); the BFF sets Secure."""

    def return_ok_secure(self, cookie, request):
        host = urllib.parse.urlsplit(request.get_full_url()).hostname
        return host in ("localhost", "127.0.0.1", "::1") or super().return_ok_secure(cookie, request)


class Client:
    """A browser-like client: one cookie jar (the BFF's httpOnly session cookie)."""

    def __init__(self) -> None:
        jar = http.cookiejar.CookieJar(policy=BrowserCookiePolicy())
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(self, method, path, body=None, *, timeout=60, accept="application/json"):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method)
        req.add_header("accept", accept)
        if data is not None:
            req.add_header("content-type", "application/json")
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                status, headers, raw = resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            status, headers, raw = err.code, err.headers, err.read()
        text = raw.decode("utf-8", "replace")
        if "event-stream" in (headers.get("content-type") or ""):
            return status, headers, text
        try:
            return status, headers, json.loads(text) if text else None
        except ValueError:
            return status, headers, text


results = []
context = {}


def step(name, fn, *, needs=()):
    missing = [k for k in needs if k not in context]
    if missing:
        results.append((name, "SKIP", f"needs {', '.join(missing)}", 0))
        return
    t0 = time.perf_counter()
    try:
        detail = fn() or ""
        outcome = "PASS"
    except AssertionError as exc:
        detail, outcome = str(exc), "FAIL"
    except Exception as exc:  # noqa: BLE001 - reported in the table
        detail, outcome = f"{type(exc).__name__}: {exc}", "FAIL"
    results.append((name, outcome, str(detail)[:90], int((time.perf_counter() - t0) * 1000)))


def expect(status, body, *codes):
    if status not in codes:
        detail = body.get("detail") if isinstance(body, dict) else str(body)[:120]
        raise AssertionError(f"HTTP {status} (expected {'/'.join(map(str, codes))}): {detail}")


anon, admin, user = Client(), Client(), Client()
admin_name, admin_password = admin_credentials()
user_name = f"e2e-{secrets.token_hex(4)}"
user_password = secrets.token_urlsafe(18)


def web_health():
    status, _, body = anon.call("GET", "/health", timeout=10)
    expect(status, body, 200)
    return "web up"


def capabilities():
    status, _, body = anon.call("GET", "/api/v1/capabilities")
    expect(status, body, 200)
    assert body.get("models") is not None and body.get("rules"), "no models/rules"
    source = (body.get("catalog_status") or {}).get("source", "?")
    return f"{len(body['models'])} models (catalog: {source}), {len(body['rules'])} rules"


def datasets():
    status, _, body = anon.call("GET", "/api/v1/datasets")
    expect(status, body, 200)
    items = [item for ds in body for item in ds["items"]]
    assert items, "no dataset items seeded"
    context["item_id"] = items[0]["id"]
    return f"{len(body)} datasets, {len(items)} items"


def register():
    status, _, body = anon.call("POST", "/api/v1/auth/register", {"username": user_name, "password": user_password})
    expect(status, body, 201)
    return "pending user created"


def admin_login():
    assert admin_password, "no admin password (set E2E_ADMIN_PASSWORD or ADMIN_PASSWORD in .env)"
    status, _, body = admin.call("POST", "/api/v1/auth/login", {"username": admin_name, "password": admin_password})
    expect(status, body, 200)
    assert not any(k in body for k in ("token", "access_token", "session_token")), "token leaked to the browser"
    context["admin"] = True
    return "session cookie set, no token in the body"


def authorize():
    status, _, body = admin.call("GET", "/api/v1/admin/users")
    expect(status, body, 200)
    target = next((u for u in body if u["username"] == user_name), None)
    assert target is not None, "registered user not listed"
    context["user_id"] = target["id"]  # from here on, the cleanup step deletes the user even if a step fails
    assert not target.get("is_authorized"), "new user is already authorized"
    status, _, body = admin.call("PATCH", f"/api/v1/admin/users/{target['id']}", {"is_authorized": True})
    expect(status, body, 200)
    context["authorized"] = True
    return "pending user authorized"


def user_login():
    status, _, body = user.call("POST", "/api/v1/auth/login", {"username": user_name, "password": user_password})
    expect(status, body, 200)
    status, _, me = user.call("GET", "/api/v1/auth/me")
    expect(status, me, 200)
    assert (me.get("user") or {}).get("username") == user_name, "session is not the new user"
    assert me.get("can_save"), "authorized user cannot save"
    context["user"] = True
    return "logged in, can_save"


def item():
    status, _, body = anon.call("GET", f"/api/v1/items/{context['item_id']}")
    expect(status, body, 200)
    assert body.get("specification"), "empty specification"
    context["spec"] = body["specification"]
    if body.get("diagrams"):
        context["diagram"] = body["diagrams"][0]["content"]
    return f"{context['item_id']}: {len(body['specification'])} chars, {len(body.get('diagrams', []))} diagrams"


def search():
    words = [w for w in context["spec"].split() if w.isalpha() and len(w) > 4][:12]
    query = {"query": " ".join(words) or "component", "mode": "lexical", "page_size": 10,
             "exclude_item_ids": [context["item_id"]]}
    deadline = time.monotonic() + INDEX_WAIT
    while True:
        status, _, body = user.call("POST", "/api/v1/search/specifications/from-text", query)
        if status != 503 or time.monotonic() > deadline:
            break
        time.sleep(5)  # index still building (search service startup)
    expect(status, body, 200)
    hits = body.get("hits", [])
    assert hits, "no hits"
    assert all(h["item_id"] != context["item_id"] for h in hits), "excluded item returned"
    return f"{len(hits)} hits, excluded item absent, top {hits[0]['item_id']}"


def evaluate():
    # The item's expert diagram: valid PlantUML, so both metrics must compute.
    candidate = context.get("diagram", DIAGRAM)
    request = {"candidate": candidate, "specification": context["spec"], "metrics": ["syntax", "heuristics"]}
    status, _, body = user.call("POST", "/api/v1/evaluate", request, timeout=120)
    expect(status, body, 200)
    by_metric = {r["metric"]: r for r in body["results"]}
    assert set(by_metric) == {"syntax", "heuristics"}, f"metrics {sorted(by_metric)}"
    bad = {m: r.get("status") for m, r in by_metric.items() if r.get("status") not in (None, "ok")}
    assert not bad, f"metric status {bad}: {[r.get('error') for r in by_metric.values() if r.get('error')]}"
    context["report"] = body
    return f"syntax={by_metric['syntax'].get('raw_value')} decision={by_metric['syntax'].get('decision')}"


MODES = [
    ("zero-shot (SSE)", {}, {}),
    ("few-shot k=2", {"few_shot": {"enabled": True, "k": 2}}, {}),
    ("CoT (thinking)", {"cot": {"enabled": True}}, {}),
    ("few-shot + CoT", {"few_shot": {"enabled": True, "k": 2}, "cot": {"enabled": True}}, {}),
    ("RAG lexical", {"few_shot": {"enabled": True, "k": 2}, "rag": {"enabled": True, "mode": "lexical"}}, {}),
    ("RAG + CoT", {"few_shot": {"enabled": True, "k": 2}, "rag": {"enabled": True, "mode": "lexical"},
                   "cot": {"enabled": True}}, {}),
    ("GCD", {"gcd": True}, {}),
    ("agentic (MCP tools)", {}, {"enabled": True, "max_iterations": 3}),
]


def generate(label, prompting, agentic):
    def run():
        request = {"specification": context["spec"], "source_item_id": context["item_id"], "model": MODEL,
                   "prompting": prompting, "agentic": agentic or {"enabled": False},
                   "decoding": {"max_tokens": 4096}}
        if label.endswith("(SSE)"):
            status, headers, text = admin.call("POST", "/api/v1/generate", request, timeout=900,
                                               accept="text/event-stream")
            expect(status, text, 200)
            record, error = None, None
            for line in text.splitlines():
                if line.startswith("data: "):
                    event = json.loads(line[6:])
                    if event.get("type") == "record":
                        record = event["data"]["record"]
                    elif event.get("type") == "error":
                        error = event["data"].get("message")
            assert record is not None, f"no record event ({error or 'stream ended'})"
        else:
            status, _, record = admin.call("POST", "/api/v1/generate", request, timeout=900)
            expect(status, record, 200)
        assert record.get("diagram"), f"no diagram (stop_reason={record.get('stop_reason')})"
        assert context["item_id"] in record.get("excluded_item_ids", []), "source item not excluded"
        context.setdefault("record", record)
        tools = sum(1 for s in record.get("trace", []) if s.get("type") == "tool_call")
        if agentic:
            assert tools, "agent made no tool call"
        examples = len(record.get("examples") or [])
        ms = (record.get("timings") or {}).get("total_ms")
        return f"stop={record.get('stop_reason')} examples={examples} tools={tools} {ms} ms"
    return run


def save_generation():
    record = context.get("record") or {
        "config": {"specification": context["spec"], "source_item_id": context["item_id"], "model": MODEL},
        "diagram": DIAGRAM, "raw_output": DIAGRAM,
    }
    status, _, body = user.call("POST", "/api/v1/generations", {"name": "e2e smoke", "record": record})
    expect(status, body, 201)
    context["generation_id"] = body["id"]
    return f"saved ({'generated' if 'record' in context else 'synthetic'} record)"


def save_evaluation():
    status, _, body = user.call("POST", "/api/v1/evaluations",
                                {"report": context["report"], "generation_id": context["generation_id"]})
    expect(status, body, 201)
    context["evaluation_id"] = body["id"]
    return "linked to the saved generation"


def feedback():
    status, _, body = user.call("POST", "/api/v1/feedback", {"target_type": "generation", "target_id":
                                context["generation_id"], "rating": "up", "comment": "e2e smoke"})
    expect(status, body, 201)
    context["feedback_id"] = body["id"]
    return "thumbs up stored"


def data_listing():
    status, headers, gens = user.call("GET", "/api/v1/generations?sort=date&order=desc")
    expect(status, gens, 200)
    assert any(g["id"] == context["generation_id"] for g in gens), "generation not listed"
    status, _, evals = user.call("GET", f"/api/v1/evaluations?generation_id={context['generation_id']}")
    expect(status, evals, 200)
    assert any(e["id"] == context["evaluation_id"] for e in evals), "evaluation not listed"
    status, _, record = user.call("GET", f"/api/v1/generations/{context['generation_id']}")
    expect(status, record, 200)
    status, _, fbs = user.call("GET", "/api/v1/feedback")
    expect(status, fbs, 200)
    assert any(f["id"] == context["feedback_id"] for f in fbs), "feedback not listed"
    return f"{headers.get('x-total-count', '?')} generation(s), evaluation and feedback listed"


def anonymous_save_refused():
    status, _, body = anon.call("POST", "/api/v1/generations", {"name": "x", "record": {"config": {
        "specification": "x", "model": MODEL}}})
    expect(status, body, 401, 403)
    return f"HTTP {status}"


def admin_listing():
    status, _, users = admin.call("GET", "/api/v1/admin/users")
    expect(status, users, 200)
    status, _, fbs = admin.call("GET", "/api/v1/admin/feedback")
    expect(status, fbs, 200)
    assert any(f["id"] == context["feedback_id"] for f in fbs), "feedback missing in the admin export"
    return f"{len(users)} users, {len(fbs)} feedback entries"


def logout():
    status, _, body = user.call("POST", "/api/v1/auth/logout")
    expect(status, body, 204)
    status, _, me = user.call("GET", "/api/v1/auth/me")
    expect(status, me, 200)
    assert me.get("user") is None, "still logged in"
    return "session ended"


def cleanup():
    status, _, body = admin.call("DELETE", f"/api/v1/admin/users/{context['user_id']}")
    expect(status, body, 204)
    return "test user and its data deleted"


step("web health", web_health)
step("capabilities", capabilities)
step("datasets", datasets)
step("register (pending)", register)
step("admin login (BFF)", admin_login)
step("admin authorizes user", authorize, needs=("admin",))
step("user login (BFF) + me", user_login, needs=("authorized",))
step("item detail", item, needs=("item_id",))
step("search lexical", search, needs=("user", "spec"))
step("evaluate syntax+heuristics", evaluate, needs=("user", "spec"))
if LLM:
    for label, prompting, agentic in MODES:
        step(f"generate: {label}", generate(label, prompting, agentic), needs=("admin", "spec"))
step("save generation", save_generation, needs=("user", "spec"))
step("save evaluation", save_evaluation, needs=("generation_id", "report"))
step("feedback", feedback, needs=("generation_id",))
step("data listing", data_listing, needs=("evaluation_id", "feedback_id"))
step("anonymous save refused", anonymous_save_refused)
step("admin listing", admin_listing, needs=("admin", "feedback_id"))
step("logout", logout, needs=("user",))
if not KEEP:
    step("cleanup (delete user)", cleanup, needs=("admin", "user_id"))

width = max(len(r[0]) for r in results)
print(f"\nCompoGen e2e against {BASE} (generation steps: {'on' if LLM else 'off, set E2E_LLM=1'})\n")
print(f"{'step':<{width}}  result  {'ms':>7}  detail")
print(f"{'-' * width}  ------  {'-' * 7}  ------")
for name, outcome, detail, ms in results:
    print(f"{name:<{width}}  {outcome:<6}  {ms:>7}  {detail}")
failed = sum(1 for r in results if r[1] == "FAIL")
skipped = sum(1 for r in results if r[1] == "SKIP")
print(f"\n{len(results) - failed - skipped} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
PY
