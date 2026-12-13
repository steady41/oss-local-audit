#!/usr/bin/env python3
"""IR-WOO-TOKEN-CI: guest Cart-Token swap/forgery probe (CI loopback only).

Adapted from local agent19 probe (agent19-woo-token/probe.py), stripped for CI:
- base URL comes from argv/env (no absolute paths in this file)
- raw tokens and raw user_id values stay in memory only, never printed/written
- recorded output is masked only: status, item_count, bind sha256[:8], token lengths
No cookies are ever sent (default opener, no cookie jar); the only credential
presented is the Cart-Token header under test.
"""
import base64, hashlib, json, os, sys, time, urllib.request, urllib.error

PRODUCT_ID = int(sys.argv[1])
OUT = sys.argv[2]
BASE = (sys.argv[3] if len(sys.argv) > 3 else os.environ.get("WOO_TOKEN_BASE", "http://127.0.0.1:8791")) + "/wp-json/?rest_route="


def h8(s):
    return hashlib.sha256(s.encode()).hexdigest()[:8] if s else None


def b64d(seg):
    seg += "=" * (-len(seg) % 4)
    return base64.urlsafe_b64decode(seg.encode())


def b64e(raw: bytes):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode(tok):
    """Return only the raw user_id from a minted token (in-memory); caller masks it."""
    if not tok:
        return None
    parts = tok.split(".")
    if len(parts) != 3:
        return None
    try:
        pay = json.loads(b64d(parts[1]))
    except Exception:
        return None
    uid = pay.get("user_id", "")
    return str(uid) if uid else None


def req(method, route, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + route, data=data, method=method)
    if token:
        r.add_header("Cart-Token", token)
    if data:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            status, hdrs, raw = resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        status, hdrs, raw = e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    try:
        j = json.loads(raw)
    except Exception:
        j = None
    minted = hdrs.get("cart-token")
    cnt = None
    if isinstance(j, dict):
        for k in ("items_count", "item_count"):
            if k in j:
                cnt = j[k]
                break
        if cnt is None and isinstance(j.get("items"), list):
            cnt = len(j["items"])
    return {
        "status": status,
        "item_count": cnt,
        "minted_len": len(minted) if minted else None,
        "bind_sha8": h8(decode(minted)) if minted else None,
        "_minted_raw": minted,
    }


def rec(name, presented_tok, case):
    """Masked entry only: status/item_count/bind-sha8/token-len (+presented_len)."""
    entry = {
        "case": name,
        "status": case["status"],
        "item_count": case["item_count"],
        "presented_len": len(presented_tok) if presented_tok else None,
        "minted_len": case["minted_len"],
        "bind_sha8": case["bind_sha8"],
    }
    case.pop("_minted_raw", None)
    return entry


def forge(header, payload, sig):
    return b64e(json.dumps(header, separators=(",", ":")).encode()) + "." + \
           b64e(json.dumps(payload, separators=(",", ":")).encode()) + "." + sig


def payload_of(tok):
    return json.loads(b64d(tok.split(".")[1]))


def header_of(tok):
    return json.loads(b64d(tok.split(".")[0]))


# wait for server (loopback php -S started by the workflow)
r = None
for i in range(30):
    try:
        r = req("GET", "/wc/store/v1/cart")
        break
    except Exception:
        time.sleep(2)
if r is None:
    print(json.dumps({"error": "server never came up"}))
    sys.exit(1)

results = []

# A mint (no token, no cookies)
TA = r["_minted_raw"]
uidA = decode(TA)
results.append(rec("0-A mint (no token)", None, r))

# B mint (fresh guest, distinct session)
b = req("GET", "/wc/store/v1/cart")
TB = b["_minted_raw"]
uidB = decode(TB)
results.append(rec("B mint (no token)", None, b))

# A add free product created via wp-cli in workflow setup
add = req("POST", "/wc/store/v1/cart/add-item", token=TA, body={"id": PRODUCT_ID, "quantity": 1})
results.append(rec("A add-item free product", TA, add))

# A control with original TA
ga = req("GET", "/wc/store/v1/cart", token=TA)
results.append(rec("A control GET with TA", TA, ga))

# Swap: fresh client (no cookies ever sent) presents A's token -> bearer by design
swap = req("GET", "/wc/store/v1/cart", token=TA)
results.append(rec("4-swap fresh presents TA", TA, swap))

payA = payload_of(TA)
hdrA = header_of(TA)
sigA = TA.split(".")[2]

# 5a forged: user_id edited A->B, original signature kept, no resigning
p5a = dict(payA)
p5a["user_id"] = uidB
t5a = forge(hdrA, p5a, sigA)
results.append(rec("5a-forged user_id A->B orig-sig", t5a, req("GET", "/wc/store/v1/cart", token=t5a)))

# 5b forged: alg=none, empty signature, payload = A's claims
t5b = forge({"alg": "none", "typ": "JWT"}, payA, "")
results.append(rec("5b-alg-none empty-sig payload=A", t5b, req("GET", "/wc/store/v1/cart", token=t5b)))

# 5c forged: expired exp edited, A's payload, original signature
p5c = dict(payA)
p5c["exp"] = 1000000000
t5c = forge(hdrA, p5c, sigA)
results.append(rec("5c-expired exp edited orig-sig", t5c, req("GET", "/wc/store/v1/cart", token=t5c)))

# Replay: A token again after forged attempts -> still A's cart if bearer model holds
replay = req("GET", "/wc/store/v1/cart", token=TA)
results.append(rec("replay TA after forged attempts", TA, replay))

summary = {
    "product_id": PRODUCT_ID,
    "A_bind_sha8": h8(uidA),
    "B_bind_sha8": h8(uidB),
    "A_token_len": len(TA) if TA else None,
    "B_token_len": len(TB) if TB else None,
    "A_B_tokens_distinct": TA != TB,
    "results": results,
}
with open(OUT, "w") as f:
    json.dump(summary, f, indent=2)
print(json.dumps(summary, indent=2))
