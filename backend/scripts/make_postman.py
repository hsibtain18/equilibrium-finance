"""Build the API collection and environments from the app's OpenAPI schema.

Run from backend/:  .venv/bin/python scripts/make_postman.py
Writes to ../postman/. Re-run after the API changes, then re-import the files.

The files are Postman v2.1, which Bruno imports too. Keep the scripts to plain
`pm.environment.set` and `pm.response.json()` so Bruno can translate them.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "postman"
METHODS = ("get", "post", "put", "patch", "delete")
API = "/api/v1"

FOLDER_ORDER = [
    "health", "auth", "onboarding", "accounts", "categories", "transactions", "imports", "transfers",
    "people", "friends", "ious", "groups", "budgets", "savings", "recurring", "reports",
    "home", "merchants", "ai", "plan", "platform", "settings", "receipts", "social",
    "admin-config", "admin-data",
]

# Path parameter -> variable name, where they differ.
PATH_VARS = {"key": "config_key", "filename": "receipt_filename", "import_id": "import_id"}

# name -> (default value, secret)
ENV_VARS: list[tuple[str, str, bool]] = [
    # The seeded demo login (db/seeds/demo_users.md). The password is not marked
    # secret because Bruno blanks secret values on import.
    ("email", "demo@equilibrium.finance", False),
    ("password", "EquilibriumDemo1!", False),
    ("full_name", "Test User", False),
    ("country_code", "PK", False),
    ("admin_key", "", True),
    ("access_token", "", True),
    ("refresh_token", "", True),
    ("google_client_id", "", False),
    ("google_client_secret", "", True),
    ("friend_email", "", False),
    ("reset_email", "", False),
    ("today", "", False),
    ("year", "", False),
    ("month", "", False),
    ("account_id", "", False),
    ("second_account_id", "", False),
    ("category_id", "", False),
    ("txn_id", "", False),
    ("import_id", "", False),
    ("statement_password", "", False),
    ("person_id", "", False),
    ("group_id", "", False),
    ("iou_id", "", False),
    ("goal_id", "", False),
    ("budget_id", "", False),
    ("rule_id", "", False),
    ("request_id", "", False),
    ("notif_id", "", False),
    ("memory_id", "", False),
    ("provider_key", "google", False),
    ("config_key", "google.client_id", False),
    ("receipt_filename", "", False),
]

# Sample request bodies. "#name" means the variable goes in unquoted (a number).
BODIES: dict[tuple[str, str], object] = {
    ("post", "/auth/register"): {
        "email": "{{email}}", "password": "{{password}}",
        "full_name": "{{full_name}}", "country_code": "{{country_code}}",
    },
    ("post", "/auth/login"): {"email": "{{email}}", "password": "{{password}}"},
    ("post", "/auth/refresh"): {"refresh_token": "{{refresh_token}}"},
    ("post", "/auth/logout"): {"refresh_token": "{{refresh_token}}"},
    ("put", "/auth/me/country"): {"country_code": "{{country_code}}"},
    ("post", "/auth/social-providers"): {
        "provider_key": "{{provider_key}}", "display_name": "Google",
        "client_id": "{{google_client_id}}", "client_secret": "{{google_client_secret}}",
        "icon": "google", "enabled": True, "sort_order": 0,
    },
    ("patch", "/auth/social-providers/{provider_key}"): {"enabled": True},
    ("post", "/auth/social/exchange"): {"code": "paste-the-one-time-code-from-the-callback"},
    ("post", "/auth/social/login"): {
        "provider": "google", "id_token": "paste-a-google-id-token-here", "country_code": "{{country_code}}",
    },
    ("post", "/admin/config"): {"key": "google.client_id", "value": "{{google_client_id}}"},
    ("put", "/admin/config"): {
        "items": [
            {"key": "google.client_id", "value": "{{google_client_id}}"},
            {"key": "google.client_secret", "value": "{{google_client_secret}}"},
        ]
    },
    ("put", "/admin/config/google"): {
        "client_id": "{{google_client_id}}", "client_secret": "{{google_client_secret}}",
    },
    ("put", "/admin/config/{key}"): {"value": "{{google_client_id}}", "description": "What this is for"},
    ("patch", "/admin/config/{key}"): {"description": "Updated description"},
    ("post", "/admin/data/reset-user"): {
        "email": "{{reset_email}}", "delete_account": False, "reload_sample": False,
    },
    ("post", "/admin/data/purge-test-accounts"): {"prefix": "qa", "dry_run": True},
    ("post", "/admin/data/set-plan"): {"email": "{{reset_email}}", "plan": "plus"},
    ("put", "/admin/config/plan-limits"): {"enabled": True},
    ("post", "/auth/email/verify"): {"code": "paste-the-emailed-code"},
    ("post", "/auth/password/forgot"): {"email": "{{reset_email}}"},
    ("post", "/auth/password/reset"): {
        "email": "{{reset_email}}", "code": "paste-the-emailed-code", "new_password": "choose-a-new-password",
    },
    # Typed by hand on purpose: these two must not work on the demo login by just pressing Send.
    ("post", "/me/clear-data"): {"password": "type-your-password-to-confirm"},
    ("post", "/me/delete"): {"password": "type-your-password-to-confirm"},
    ("patch", "/accounts/{account_id}"): {"name": "Cash wallet"},
    ("patch", "/categories/{category_id}"): {"name": "Dining out"},
    ("patch", "/budgets/{budget_id}"): {"limit_amount": "12000"},
    ("patch", "/groups/{group_id}"): {"name": "Renamed trip"},
    ("post", "/groups/{group_id}/members"): {"person_ids": ["{{person_id}}"]},
    ("patch", "/people/{person_id}"): {"phone": "+923001234567"},
    ("patch", "/ious/{iou_id}"): {"note": "Updated note"},
    ("post", "/accounts"): {"name": "Cash", "account_type": "cash", "opening_balance": "50000"},
    ("post", "/categories"): {"name": "Eating out", "kind": "expense", "icon": "restaurant"},
    ("post", "/transactions"): {
        "txn_type": "expense", "account_id": "{{account_id}}", "amount": "1200",
        "occurred_on": "{{today}}", "merchant": "Grocery store",
    },
    ("post", "/transactions/expenses"): {
        "account_id": "{{account_id}}", "amount": "800", "occurred_on": "{{today}}", "merchant": "Fuel",
    },
    ("post", "/transactions/expenses/rich"): {
        "account_id": "{{account_id}}", "amount": "1000", "occurred_on": "{{today}}",
        "merchant": "Dinner", "split_mode": "equal",
        "splits": [{"person_id": None}, {"person_id": "{{person_id}}"}],
    },
    ("patch", "/transactions/{txn_id}"): {"note": "Edited from the API collection"},
    ("post", "/transfers"): {
        "from_account_id": "{{account_id}}", "to_account_id": "{{second_account_id}}",
        "amount": "100", "occurred_on": "{{today}}",
    },
    ("post", "/imports"): {
        "client_key": "postman-{{$guid}}", "account_id": "{{account_id}}", "file_name": "statement.pdf",
        "balance": "keep", "closing_balance": None,
        "rows": [{
            "occurred_on": "{{today}}", "description": "POS PURCHASE KFC", "merchant": "KFC",
            "amount": "1850", "direction": "out",
        }],
    },
    ("post", "/people"): {"display_name": "Sample Friend"},
    ("post", "/people/{person_id}/settle"): {"amount": "100", "direction": "they_owe"},
    ("post", "/friends/requests"): {"email": "{{friend_email}}", "name": "Friend"},
    ("post", "/ious"): {"person_id": "{{person_id}}", "direction": "they_owe", "amount": "500", "note": "Lunch"},
    ("post", "/ious/{iou_id}/settle"): {"amount": "100"},
    ("post", "/groups"): {"name": "Weekend Trip", "group_type": "trip", "member_person_ids": ["{{person_id}}"]},
    ("post", "/groups/{group_id}/settle"): {},
    ("post", "/budgets"): {
        "category_id": "{{category_id}}", "year": "#year", "month": "#month", "limit_amount": "10000",
    },
    ("post", "/savings"): {"name": "Laptop", "target_amount": "100000", "current_amount": "0"},
    ("post", "/savings/{goal_id}/contribute"): {"amount": "500"},
    ("post", "/savings/{goal_id}/withdraw"): {"amount": "100"},
    ("patch", "/savings/{goal_id}"): {"target_amount": "120000"},
    ("post", "/recurring"): {
        "account_id": "{{account_id}}", "txn_type": "expense", "amount": "2500",
        "merchant": "Internet", "frequency": "monthly", "start_on": "{{today}}",
    },
    ("patch", "/recurring/{rule_id}"): {"is_active": False},
    ("post", "/offline-drafts"): {"payload_json": "{\"merchant\":\"Offline coffee\",\"amount\":\"300\"}"},
    ("post", "/push/register"): {"endpoint": "firebase-device-token", "lang": "en"},
    ("post", "/push/unregister"): {"endpoint": "firebase-device-token"},
    ("patch", "/settings"): {"hide_balances": False},
    ("post", "/onboarding/sample-data/populate"): {"country_code": "{{country_code}}"},
    ("post", "/ai/parse-expense"): {"text": "Paid 500 for lunch"},
    ("post", "/ai/parse"): {"text": "Paid 500 for lunch"},
    ("post", "/ai/plan"): {"text": "Add a cash account with 1000"},
    ("post", "/ai/plan/preview"): {
        "actions": [{"type": "create_account", "name": "Wallet", "account_type": "wallet"}]
    },
    ("post", "/ai/plan/apply"): {
        "actions": [{"type": "create_account", "name": "Wallet", "account_type": "wallet"}]
    },
    ("post", "/ai/learn"): {"merchant": "Grocery store", "category_id": "{{category_id}}"},
    ("post", "/ai/ask"): {"question": "How much did I spend this month?"},
}

# Text fields sent next to the file: name, value, switched on.
FORM_FIELDS = {
    "/imports/read": [
        ("account_id", "{{account_id}}", True),
        ("password", "{{statement_password}}", False),
        ("columns", '{"date": 0, "description": 1, "debit": 2, "credit": 3}', False),
        ("day_first", "true", False),
    ],
}

# Query parameters that are switched on, with their value.
QUERY_VALUES = {
    ("/friends/search", "email"): "{{friend_email}}",
    ("/merchants/match", "merchant"): "Grocery store",
    ("/merchants/search", "q"): "gro",
}

# POST result -> variable that keeps its id.
CAPTURE_ID = {
    "/accounts": "account_id",
    "/categories": "category_id",
    "/transactions": "txn_id",
    "/transactions/expenses": "txn_id",
    "/transactions/expenses/rich": "txn_id",
    "/imports": "import_id",
    "/people": "person_id",
    "/groups": "group_id",
    "/ious": "iou_id",
    "/savings": "goal_id",
    "/budgets": "budget_id",
    "/recurring": "rule_id",
}

# GET list -> variable that keeps the first id.
CAPTURE_FIRST = {
    "/accounts": "account_id",
    "/categories": "category_id",
    "/transactions": "txn_id",
    "/imports": "import_id",
    "/people": "person_id",
    "/groups": "group_id",
    "/ious": "iou_id",
    "/savings": "goal_id",
    "/budgets": "budget_id",
    "/recurring": "rule_id",
    "/notifications": "notif_id",
    "/ai/memory": "memory_id",
}

DESTRUCTIVE = {
    ("post", "/me/clear-data"),
    ("post", "/me/delete"),
    ("post", "/admin/data/reset-user"),
    ("post", "/admin/data/purge-test-accounts"),
    ("post", "/onboarding/reset-first-login"),
    ("post", "/onboarding/sample-data/clear"),
}

SET_DATE = [
    'const now = new Date();',
    'pm.environment.set("today", now.toISOString().slice(0, 10));',
    'pm.environment.set("year", String(now.getFullYear()));',
    'pm.environment.set("month", String(now.getMonth() + 1));',
]


def test_script(method: str, route: str) -> list[str]:
    """Save tokens and ids from the response into the environment."""
    if method == "post" and route in ("/auth/login", "/auth/register", "/auth/refresh",
                                      "/auth/social/login", "/auth/social/exchange"):
        return [
            "const body = pm.response.json();",
            "const tokens = body.tokens || body;",
            "if (tokens.access_token) {",
            '    pm.environment.set("access_token", tokens.access_token);',
            '    pm.environment.set("refresh_token", tokens.refresh_token);',
            "}",
        ]
    if method == "post" and route in CAPTURE_ID:
        lines = [
            "const body = pm.response.json();",
            "if (body.id) {",
            f'    pm.environment.set("{CAPTURE_ID[route]}", body.id);',
            "}",
        ]
        return lines
    if method == "get" and route in CAPTURE_FIRST:
        lines = [
            "const rows = pm.response.json();",
            "if (Array.isArray(rows) && rows.length > 0) {",
            f'    pm.environment.set("{CAPTURE_FIRST[route]}", rows[0].id);',
            "}",
        ]
        if route == "/accounts":
            lines += [
                "if (Array.isArray(rows) && rows.length > 1) {",
                '    pm.environment.set("second_account_id", rows[1].id);',
                "}",
            ]
        return lines
    if method == "get" and route == "/friends/requests":
        return [
            "const body = pm.response.json();",
            "if (body.incoming && body.incoming.length > 0) {",
            '    pm.environment.set("request_id", body.incoming[0].id);',
            "}",
        ]
    return []


def auth_for(path: str, op: dict) -> tuple[dict, list[dict]]:
    """Set auth on every request, so neither tool depends on inheritance."""
    admin = path.startswith(f"{API}/admin/") or any(
        p["in"] == "header" and p["name"].lower() == "x-admin-key" for p in op.get("parameters", [])
    )
    if admin:
        return {"type": "noauth"}, [{"key": "X-Admin-Key", "value": "{{admin_key}}"}]
    if op.get("security"):
        return {"type": "bearer", "bearer": [{"key": "token", "value": "{{access_token}}", "type": "string"}]}, []
    return {"type": "noauth"}, []


def build_item(path: str, method: str, op: dict) -> dict:
    route = path[len(API):] if path.startswith(API) else path
    auth, headers = auth_for(path, op)

    postman_path = re.sub(r"\{(\w+)\}", lambda m: "{{%s}}" % PATH_VARS.get(m[1], m[1]), path)
    query: list[dict] = []
    for p in op.get("parameters", []):
        if p["in"] != "query":
            continue
        value = QUERY_VALUES.get((route, p["name"]))
        if value is None:
            default = p.get("schema", {}).get("default")
            if p["name"] in ("year", "month"):
                default = "{{%s}}" % p["name"]
            elif p["name"] == "country_code":
                default = "{{country_code}}"
            query.append({"key": p["name"], "value": "" if default is None else str(default),
                          "disabled": not p.get("required", False)})
        else:
            query.append({"key": p["name"], "value": value})

    raw = "{{base_url}}" + postman_path
    enabled = [q for q in query if not q.get("disabled")]
    if enabled:
        raw += "?" + "&".join(f"{q['key']}={q['value']}" for q in enabled)
    url = {"raw": raw, "host": ["{{base_url}}"], "path": [s for s in postman_path.split("/") if s]}
    if query:
        url["query"] = query

    request: dict = {"method": method.upper(), "auth": auth, "header": headers, "url": url}
    if op.get("description"):
        request["description"] = op["description"]

    content = op.get("requestBody", {}).get("content", {})
    if "multipart/form-data" in content:
        form = [{"key": "file", "type": "file", "src": ""}]
        for key, value, on in FORM_FIELDS.get(route, []):
            form.append({"key": key, "value": value, "type": "text", "disabled": not on})
        request["body"] = {"mode": "formdata", "formdata": form}
    elif "application/json" in content:
        if (method, route) not in BODIES:
            raise SystemExit(f"Add a sample body for {method.upper()} {route} in BODIES")
        text = json.dumps(BODIES[(method, route)], indent=2)
        text = re.sub(r'"#(\w+)"', r"{{\1}}", text)
        headers.append({"key": "Content-Type", "value": "application/json"})
        request["body"] = {"mode": "raw", "raw": text, "options": {"raw": {"language": "json"}}}

    name = op.get("summary") or route
    if method == "delete" or (method, route) in DESTRUCTIVE:
        name += " (deletes data)"
    item: dict = {"name": name, "request": request}

    events = []
    body_text = request.get("body", {}).get("raw", "")
    uses_date = "{{today}}" in body_text or "{{year}}" in body_text or "{{year}}" in raw
    if uses_date or any(q["value"] in ("{{year}}", "{{month}}") for q in query):
        events.append({"listen": "prerequest", "script": {"type": "text/javascript", "exec": SET_DATE}})
    lines = test_script(method, route)
    if lines:
        events.append({"listen": "test", "script": {"type": "text/javascript", "exec": lines}})
    if events:
        item["event"] = events
    return item


def build_collection(spec: dict) -> dict:
    folders: dict[str, list[dict]] = {}
    for path, ops in spec["paths"].items():
        for method in METHODS:
            op = ops.get(method)
            if not op:
                continue
            tag = (op.get("tags") or ["health"])[0]
            item = build_item(path, method, op)
            siblings = folders.setdefault(tag, [])
            # Bruno saves one file per request, so names must be unique in a folder.
            if any(other["name"] == item["name"] for other in siblings):
                item["name"] += " - " + path.rsplit("/", 1)[-1]
            siblings.append(item)

    order = {name: i for i, name in enumerate(FOLDER_ORDER)}
    return {
        "info": {
            "name": spec["info"]["title"] + " API",
            "description": (
                "Generated by backend/scripts/make_postman.py. Works in Postman and Bruno.\n\n"
                "1. Import this file and an environment, then select the environment.\n"
                "2. Fill email and password, then send auth/Login. The token is saved for you.\n"
                "3. Tokens last 15 minutes: send auth/Refresh or Login again after a 401.\n"
                "4. Admin folders need admin_key."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "item": [
            {"name": tag, "item": folders[tag]}
            for tag in sorted(folders, key=lambda t: (order.get(t, len(order)), t))
        ],
    }


def environment(name: str, base_url: str) -> dict:
    values = [{"key": "base_url", "value": base_url, "type": "default", "enabled": True}]
    values += [
        {"key": key, "value": value, "type": "secret" if secret else "default", "enabled": True}
        for key, value, secret in ENV_VARS
    ]
    return {"name": name, "values": values, "_postman_variable_scope": "environment"}


def bruno_environment(postman: dict) -> dict:
    """Bruno's own environment format; its importer rejects Postman's `values`."""
    return {
        "name": postman["name"],
        "variables": [
            {
                "name": v["key"],
                "value": v["value"],
                "type": "text",
                "enabled": True,
                "secret": v["type"] == "secret",
            }
            for v in postman["values"]
        ],
        "info": {"type": "bruno-environment"},
    }


def main() -> None:
    spec = app.openapi()
    OUT.mkdir(exist_ok=True)
    local = environment("Equilibrium - Local", "http://localhost:8000")
    render = environment("Equilibrium - Render", "https://equilibrium-finance-tu29.onrender.com")
    files = {
        "equilibrium-api.postman_collection.json": build_collection(spec),
        "local.postman_environment.json": local,
        "render.postman_environment.json": render,
        "local.bruno_environment.json": bruno_environment(local),
        "render.bruno_environment.json": bruno_environment(render),
    }
    for name, data in files.items():
        (OUT / name).write_text(json.dumps(data, indent=2) + "\n")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
