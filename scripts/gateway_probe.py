"""Read-only probe of the OpenWork server gateway using clientToken only.

GET requests only. The token is never printed; any credential-looking
fields in responses are redacted before display.
"""
import json
import re
import urllib.error
import urllib.request

from scripts.gateway import gateway_url, lab_workspace, load_client_token

# Settings come from scripts.config (found automatically); the workspace
# lookup is itself a read-only GET /workspaces.
BASE = gateway_url()
TOKEN = load_client_token()
WS = lab_workspace()

SECRET_KEY = re.compile(r"token|secret|password|passwd|api[_-]?key|apikey|authorization|cookie|credential|bearer|session[_-]?key|private", re.I)


def redact(v):
    if isinstance(v, dict):
        return {k: ("<redacted>" if SECRET_KEY.search(k) and not isinstance(v[k], (dict, list, bool)) and v[k] not in (None, "") else redact(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [redact(x) for x in v]
    if isinstance(v, str):
        v = v.replace(TOKEN, "<redacted>")
        return re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1<redacted>", v)
    return v


def get(path):
    req = urllib.request.Request(BASE + path, headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    except Exception as e:  # connection errors etc.
        return None, f"{type(e).__name__}: {e}"
    try:
        return status, redact(json.loads(body))
    except ValueError:
        return status, redact(body.decode("utf-8", "replace")[:500])


def show(path, data, status, limit=1500):
    print(f"\n===== GET {path}  ->  HTTP {status} =====")
    text = json.dumps(data, indent=1) if not isinstance(data, str) else data
    print(text[:limit] + ("\n... [truncated]" if len(text) > limit else ""))


results = {}
for p in ["/health", "/whoami", "/workspaces", f"/workspace/{WS}/mcp"]:
    s, d = get(p)
    results[p] = (s, d)
    show(p, d, s)

# Larger responses: summarize instead of dumping
p = f"/w/{WS}/opencode/provider"
s, d = get(p)
results[p] = (s, d)
print(f"\n===== GET {p}  ->  HTTP {s} =====")
if isinstance(d, dict) and "all" in d:
    connected = d.get("connected", [])
    print("connected providers:", connected)
    print("defaults:", d.get("default"))
    print(f"catalog: {len(d['all'])} providers")
    for prov in d["all"]:
        pid = prov.get("id", "")
        if re.search(r"anthropic|google|gemini|vertex|opencode|ollama", pid, re.I):
            models = list((prov.get("models") or {}).keys())
            print(f"  [{pid}] {prov.get('name')}  env={prov.get('env')}  models={len(models)}  connected={pid in connected}")
            print("     e.g.", ", ".join(models[:8]))
else:
    show(p, d, s)

p = f"/w/{WS}/opencode/agent"
s, d = get(p)
results[p] = (s, d)
print(f"\n===== GET {p}  ->  HTTP {s} =====")
if isinstance(d, list):
    for a in d:
        m = a.get("model") or {}
        print(f"  {a.get('name'):20} mode={a.get('mode'):9} native={a.get('native')}  model={m.get('providerID','-')}/{m.get('modelID','-')}  "
              f"desc={(a.get('description') or '')[:70]!r}")
else:
    show(p, d, s)

p = f"/w/{WS}/opencode/mcp"
s, d = get(p)
show(p, d, s)
