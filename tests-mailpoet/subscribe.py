#!/usr/bin/env python3
"""GA5: subscribe markers via the LOCAL MailPoet JSON API (loopback admin-ajax).

Unauthenticated path: POST wp-admin/admin-ajax.php?action=mailpoet with a fresh
mailpoet_token nonce (action=mailpoet_token), endpoint=subscribers, method=subscribe,
obfuscated field names from setup.json. Markers are benign sentinel values only.
"""
import json, os, sys, urllib.parse, urllib.request

WP_URL = os.environ.get("WP_URL", "http://127.0.0.1:8911").rstrip("/")
root = os.environ.get("RESULTS_DIR", "results")
setup = json.load(open(os.path.join(root, "setup.json")))
F = setup["fields"]

MARKERS = [
    ("m1", "ga5m1@example.local", "ZZGA5<b>M</b>"),
    ("m2", "ga5m2@example.local", 'ZZGA5"data-x="1'),
    ("m3", "ga5m3@example.local", "=ZZGA5FORMULA"),
    ("m4", "ga5m4@example.local", " =ZZGA5FORMULA"),  # leading-space variant (agent36 gap)
]

def post(url, data):
    body = urllib.parse.urlencode(data, doseq=True).encode()
    req = urllib.request.Request(url, data=body)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

# fresh token (nopriv endpoint, exactly what a cached public form does)
status, body = post(f"{WP_URL}/wp-admin/admin-ajax.php?action=mailpoet_token", {})
token = json.loads(body)["token"]
print(f"token_status={status} token_len={len(token)}")

for name, email, marker in MARKERS:
    data = {
        "api_version": "v1",
        "endpoint": "subscribers",
        "method": "subscribe",
        "token": token,
        f"data[{F['email']}]": email,
        f"data[{F['segments']}][]": str(setup["segment_id"]),
        f"data[{F['cf']}]": marker,
        "data[form_id]": str(setup["form_id"]),
        "data[behavioral_signals][time_ms]": "5000",
        "data[behavioral_signals][mm_count]": "5",
        "data[behavioral_signals][kd_count]": "5",
        "data[behavioral_signals][scroll_count]": "0",
        "data[behavioral_signals][focus_count]": "1",
        "data[behavioral_signals][touch]": "false",
    }
    st, resp = post(f"{WP_URL}/wp-admin/admin-ajax.php?action=mailpoet", data)
    open(os.path.join(root, f"subscribe-{name}.json"), "w").write(resp[:8000])
    print(f"{name} marker={marker!r} http={st} resp={resp[:300]!r}")
