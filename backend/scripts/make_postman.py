"""Build the Postman collection and environments from the app's OpenAPI schema.

Run from backend/:  .venv/bin/python scripts/make_postman.py
Writes to ../postman/. Re-run after the API changes, then re-import the files in Postman.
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
NO_AUTH_SKIP = r"\/(auth\/(login|register|refresh|countries|social)|health|admin\/)"

PRE_REQUEST = r"""
// Adds the Bearer token automatically (collection auth uses {{access_token}}).
// If the token is missing or about to expire, it refreshes it, or signs in with {{email}}/{{password}}.
const path = pm.request.url.getPath();
const skip = /__SKIP__/;
if (!skip.test(path)) {
  const vars = pm.collectionVariables;
  const base = pm.variables.get('base_url');

  const expiresSoon = (jwt) => {
    try {
      const part = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      return JSON.parse(atob(part)).exp * 1000 < Date.now() + 30000;
    } catch (e) { return true; }
  };
  const save = (body) => {
    vars.set('access_token', body.access_token);
    vars.set('refresh_token', body.refresh_token);
  };
  const post = (url, body, done) => pm.sendRequest({
    url: base + url, method: 'POST',
    header: { 'Content-Type': 'application/json' },
    body: { mode: 'raw', raw: JSON.stringify(body) }
  }, done);

  const access = vars.get('access_token');
  if (!access || expiresSoon(access)) {
    const refresh = vars.get('refresh_token');
    const signIn = () => {
      const email = pm.variables.get('email'), password = pm.variables.get('password');
      if (email && password) {
        post('/api/v1/auth/login', { email, password }, (err, res) => {
          if (!err && res.code === 200) save(res.json());
        });
      }
    };
    if (refresh) {
      post('/api/v1/auth/refresh', { refresh_token: refresh }, (err, res) => {
        if (!err && res.code === 200) save(res.json()); else signIn();
      });
    } else {
      signIn();
    }
  }
}
""".replace("__SKIP__", NO_AUTH_SKIP)

TEST = r"""
// Keeps the tokens up to date from any auth response.
const path = pm.request.url.getPath();
if (/\/auth\/logout$/.test(path)) {
  pm.collectionVariables.unset('access_token');
  pm.collectionVariables.unset('refresh_token');
}
if (pm.response.code >= 200 && pm.response.code < 300) {
  try {
    const body = pm.response.json();
    if (body && body.access_token) {
      pm.collectionVariables.set('access_token', body.access_token);
      if (body.refresh_token) pm.collectionVariables.set('refresh_token', body.refresh_token);
    }
  } catch (e) { /* not JSON */ }
}
"""


def resolve(schema: dict, spec: dict, depth: int = 0) -> dict:
    if "$ref" in schema:
        node = spec
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return resolve(node, spec, depth)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if o.get("type") != "null"]
            return resolve(options[0] if options else {}, spec, depth)
    if "allOf" in schema:
        return resolve(schema["allOf"][0], spec, depth)
    return schema


def sample(schema: dict, spec: dict, name: str = "", depth: int = 0):
    schema = resolve(schema, spec)
    if "example" in schema:
        return schema["example"]
    if "default" in schema and schema["default"] is not None:
        return schema["default"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        if depth > 3:
            return {}
        return {
            k: sample(v, spec, k, depth + 1) for k, v in schema.get("properties", {}).items()
        }
    if kind == "array":
        return [] if depth > 3 else [sample(schema.get("items", {}), spec, name, depth + 1)]
    if kind == "integer":
        return schema.get("minimum", 0) or 1
    if kind == "number":
        return 1
    if kind == "boolean":
        return False
    fmt = schema.get("format")
    if fmt == "uuid":
        return "{{%s}}" % name if name.endswith("_id") else "00000000-0000-0000-0000-000000000000"
    if fmt == "date":
        return "2026-12-15"
    if fmt == "date-time":
        return "2026-12-15T09:00:00Z"
    if fmt == "email":
        return "{{email}}"
    return name or "string"


def url_for(path: str, query: list[dict]) -> dict:
    postman_path = re.sub(r"\{(\w+)\}", r"{{\1}}", path)
    parts = [p for p in postman_path.split("/") if p]
    return {
        "raw": "{{base_url}}" + postman_path,
        "host": ["{{base_url}}"],
        "path": parts,
        "query": query,
    }


def child_id_var(path: str, paths: dict) -> str | None:
    """For POST /things, the `{thing_id}` name used by /things/{thing_id}."""
    for other in paths:
        if other.startswith(path + "/{") and other.count("/") == path.count("/") + 1:
            m = re.fullmatch(r"\{(\w+)\}", other.rsplit("/", 1)[1])
            if m:
                return m.group(1)
    return None


def build_item(path: str, method: str, op: dict, spec: dict) -> dict:
    headers = [{"key": "Accept", "value": "application/json"}]
    query: list[dict] = []
    for p in op.get("parameters", []):
        if p["in"] == "header" and p["name"].lower() == "x-admin-key":
            headers.append({"key": "X-Admin-Key", "value": "{{admin_key}}"})
        elif p["in"] == "query":
            default = p.get("schema", {}).get("default")
            query.append(
                {
                    "key": p["name"],
                    "value": "" if default is None else str(default),
                    "disabled": not p.get("required", False),
                    "description": p.get("description", ""),
                }
            )

    request: dict = {
        "method": method.upper(),
        "header": headers,
        "url": url_for(path, query),
        "description": op.get("description") or op.get("summary", ""),
    }
    if not op.get("security"):
        request["auth"] = {"type": "noauth"}

    body = op.get("requestBody", {}).get("content", {}).get("application/json")
    if body:
        data = sample(body["schema"], spec)
        if path.endswith("/auth/login"):
            data = {"email": "{{email}}", "password": "{{password}}"}
        elif path.endswith("/auth/register"):
            data = {"email": "{{email}}", "password": "{{password}}", "full_name": "{{full_name}}"}
        elif path.endswith("/auth/refresh"):
            data = {"refresh_token": "{{refresh_token}}"}
        elif path.endswith("/auth/logout"):
            data = {"refresh_token": "{{refresh_token}}"}
        elif path.endswith("/admin/config"):
            google = [
                {
                    "key": "google.client_id",
                    "value": "YOUR_ID.apps.googleusercontent.com",
                    "description": "Google OAuth web client id",
                },
                {"key": "google.client_secret", "value": "YOUR_CLIENT_SECRET"},
            ]
            data = {"items": google} if method == "put" else google[0]
        elif path.endswith("/admin/config/google"):
            data = {"client_id": "{{google_client_id}}", "client_secret": "{{google_client_secret}}"}
        elif path.endswith("/admin/config/{key}"):
            data = {"value": "new value", "description": "What this is for"}
            if method == "patch":
                data = {"value": "new value"}
        request["header"].append({"key": "Content-Type", "value": "application/json"})
        request["body"] = {
            "mode": "raw",
            "raw": json.dumps(data, indent=2),
            "options": {"raw": {"language": "json"}},
        }

    item: dict = {"name": f"{method.upper()} {op.get('summary') or path}", "request": request}

    var = child_id_var(path, spec["paths"]) if method == "post" else None
    if var:
        item["event"] = [
            {
                "listen": "test",
                "script": {
                    "type": "text/javascript",
                    "exec": (
                        "if (pm.response.code >= 200 && pm.response.code < 300) {\n"
                        "  try { const b = pm.response.json(); if (b && b.id) pm.collectionVariables.set('%s', b.id); } catch (e) {}\n"
                        "}" % var
                    ).split("\n"),
                },
            }
        ]
    return item


def path_variables(spec: dict) -> dict[str, str]:
    names: set[str] = set()
    for path in spec["paths"]:
        names.update(re.findall(r"\{(\w+)\}", path))
    defaults = {"provider_key": "google", "key": "google.client_id"}
    return {n: defaults.get(n, "") for n in sorted(names)}


def build_collection(spec: dict) -> dict:
    folders: dict[str, list[dict]] = {}
    for path, ops in spec["paths"].items():
        for method in METHODS:
            op = ops.get(method)
            if not op:
                continue
            tag = (op.get("tags") or ["other"])[0]
            folders.setdefault(tag, []).append(build_item(path, method, op, spec))

    variables = [
        {"key": "access_token", "value": "", "type": "secret"},
        {"key": "refresh_token", "value": "", "type": "secret"},
        {"key": "full_name", "value": "Postman User"},
    ]
    variables += [{"key": k, "value": v} for k, v in path_variables(spec).items()]

    return {
        "info": {
            "name": spec["info"]["title"] + " API",
            "description": (
                "Generated by backend/scripts/make_postman.py.\n\n"
                "1. Import this file and an environment (Local or Render), then select the environment.\n"
                "2. Fill email and password in the environment, then send auth/POST login once (or just send any request: "
                "the collection signs in and refreshes the Bearer token by itself).\n"
                "3. Admin routes (admin-config, social providers) need admin_key in the environment."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "{{access_token}}", "type": "string"}]},
        "event": [
            {"listen": "prerequest", "script": {"type": "text/javascript", "exec": PRE_REQUEST.strip().split("\n")}},
            {"listen": "test", "script": {"type": "text/javascript", "exec": TEST.strip().split("\n")}},
        ],
        "variable": variables,
        "item": [{"name": tag, "item": items} for tag, items in sorted(folders.items())],
    }


def environment(name: str, base_url: str) -> dict:
    return {
        "name": name,
        "values": [
            {"key": "base_url", "value": base_url, "enabled": True},
            {"key": "email", "value": "demo@equilibrium.finance", "enabled": True},
            {"key": "password", "value": "", "type": "secret", "enabled": True},
            {"key": "admin_key", "value": "", "type": "secret", "enabled": True},
            {"key": "google_client_id", "value": "", "enabled": True},
            {"key": "google_client_secret", "value": "", "type": "secret", "enabled": True},
        ],
        "_postman_variable_scope": "environment",
    }


def main() -> None:
    spec = app.openapi()
    OUT.mkdir(exist_ok=True)
    files = {
        "equilibrium-api.postman_collection.json": build_collection(spec),
        "local.postman_environment.json": environment("Equilibrium - Local", "http://localhost:8000"),
        "render.postman_environment.json": environment(
            "Equilibrium - Render", "https://equilibrium-finance-tu29.onrender.com"
        ),
    }
    for name, data in files.items():
        (OUT / name).write_text(json.dumps(data, indent=2) + "\n")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
