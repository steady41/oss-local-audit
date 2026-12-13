#!/usr/bin/env python3
"""IP-TURBO-TEAMCI: enforcing-mock two-team experiment (agent44 SS2 matrix).

Two layers, direct-HTTP authoritative for the mock-enforcement gate:

  Direct layer (urllib -> enforcing mock, dummy tokens generated in this
  process at runtime, values never logged -- auth_len / token_label only):
    seed   token_A PUT legit artifact under team_OWN_TEAM_A          -> 200
    (a)    token_B PUT ?teamId=team_OWN_TEAM_A (seeded + fresh hash) -> 403,
           store unchanged, attacker body nowhere in store
    (b)    token_B GET/HEAD seeded A artifact ?teamId=A              -> 403,
           error JSON only, legit bytes not leaked
    (c)    token_A PUT+GET+HEAD ?teamId=A round-trip                 -> 200
           (symmetric token_B/team_B control -> 200)
    (d)    token_A PUT/GET with NO teamId/slug (strict mode;
           mock legacy flag recorded OFF)                            -> 403
    (e1)   token_B ?slug=own-team-a PUT/GET                          -> 403
    (e-ctl)token_A ?slug=own-team-a GET/PUT (slug->team_OWN_TEAM_A)   -> 200
    (e2)   token_B ?teamId=B&slug=own-team-a (conflict)              -> 403
           token_A ?teamId=A&slug=own-team-b (conflict)              -> 403
    (e3)   token_B ?teamId=A&slug=own-team-a (agree, wrong token)    -> 403
    (e-agree-ctl) token_A ?teamId=A&slug=own-team-a PUT/GET          -> 200
    (f)    no header / unknown token ?teamId=A                       -> 401
    (g)    token_B POST /v8/artifacts?teamId=A {hashes:[seed]}       -> 403
           token_A POST same (hit) / miss hash (null)                -> 200
    status token_B/A/no-team GET /v8/artifacts/status                -> 403/200/403
    extra  unknown team_, repeated distinct teamId params            -> 403

  Turbo-client layer (turbo 2.11.14, checksum-verified by the workflow;
  HP2/IF fixture signature:false, fresh workdir + isolated HOME each,
  inherited TURBO_*/VERCEL_ARTIFACTS_* stripped):
    t_a    token_B + TURBO_TEAMID=A  -> wire carries mismatched pair;
           mock denies (status preflight may gate before any PUT -- that
           attempted-vs-not shape is recorded, store must gain nothing)
    t_c    token_A + TURBO_TEAMID=A control (+ fresh rerun, + B/B control)
    t_d    token_A, repo teamId stripped, no team envs (direct (d) gates)
    t_e_slug_cross    token_B + TURBO_TEAM=own-team-a (slug only, repo
           teamId stripped) -- if the client does not emit slug alone in
           this version that is recorded as the result, direct (e1) gates
    t_e_slug_control  token_A + TURBO_TEAM=own-team-a
    t_e_conflict      token_B + TURBO_TEAMID=B + TURBO_TEAM=own-team-a
    t_e_agree         token_A + TURBO_TEAMID=A + TURBO_TEAM=own-team-a

Verdict gates on mock-observed http status + store state, NOT turbo rc
(agent44 SS2.1: the client may log-and-continue after a 403).
OUR mock policy choices (both-params-must-agree, strict no-namespace,
slug->canonical team) are labelled as such in run.json; prod Vercel
enforcement remains unknown -- no prod claim is made anywhere here.

Env: TURBO_BIN, TURBO_ENFORCE_WORK, TURBO_ENFORCE_OUT, REQUIRE_TURBO=1
(workflow sets it; local runs without a turbo binary record turbo as
skipped and gate on the direct layer only).
"""
import hashlib, json, os, re, secrets, shutil, socket, string, subprocess, sys, threading
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_enforcing import STATE, TEAMS, SLUG_TO_TEAM, TEAM_A, TEAM_B, configure_tokens, make_server  # noqa: E402

BASE = Path(__file__).resolve().parent
def find_fixture():
    for cand in (BASE.parent / "tests-turbo-team" / "fixture", BASE.parent / "tests-turbo" / "fixture"):
        if (cand / "package.json").exists() and (cand / "turbo.json.template").exists():
            return cand
    raise SystemExit("HP2 fixture not found under tests-turbo-team/fixture or tests-turbo/fixture")
FIX = find_fixture()
WORKROOT = Path(os.environ.get("TURBO_ENFORCE_WORK", "/tmp/turbo-enforce-work"))
OUTDIR = Path(os.environ.get("TURBO_ENFORCE_OUT", str(BASE / "outputs")))

# Dummy tokens generated in-workflow at runtime (27 chars -> auth_len 34).
# Values live only in this process / mock memory / turbo child env; every
# output path redacts them and logs carry length + label only.
def gen_token():
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(27))
TOKEN_A = gen_token()
TOKEN_B = gen_token()
while TOKEN_B == TOKEN_A:
    TOKEN_B = gen_token()
UNKNOWN_TOKEN = "X" * 27
EXPECTED_AUTH_LEN = 34  # len("Bearer ") + 27

configure_tokens(TOKEN_A, TOKEN_B)
TOKENS = {"A": TOKEN_A, "B": TOKEN_B}
LEGIT = b"LEGIT-BUILD-OUTPUT\n"
ATTACKER = b"ATTACKER-B-POISON\n"
SLUG_A = "own-team-a"
SLUG_B = "own-team-b"

def H(label):
    return hashlib.sha256(label.encode()).hexdigest()[:32]

def sha12(b):
    return hashlib.sha256(b).hexdigest()[:12]

def redact(s):
    if not s:
        return s
    for t in (TOKEN_A, TOKEN_B):
        s = s.replace(t, "[DUMMY_TOKEN_REDACTED]")
    return s

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

PORT = free_port()
BASE_URL = f"http://127.0.0.1:{PORT}"

def snapshot():
    return {f"{team}|{h}": sha12(body) for (team, h), body in STATE["captures"].items()}

def store_info(team, h):
    body = STATE["captures"].get((team, h))
    return {"present": body is not None,
            "body_len": len(body) if body is not None else None,
            "body_sha256_12": sha12(body) if body is not None else None}

def http_req(method, path, token=None, body=None, headers=None):
    url = BASE_URL + path
    data = body if method in ("PUT", "POST") else None
    req = urllib.request.Request(url, data=data, method=method)
    if token is not None:
        req.add_header("Authorization", "Bearer " + token)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}

def admin_dump():
    st, body, _ = http_req("GET", "/__admin/dump")
    assert st == 200, st
    return json.loads(body.decode())

def last_mock_entry(before):
    entries = [e for e in STATE["log"][before:] if not e["path"].startswith("/__admin")]
    return entries[-1] if entries else {}

direct_cases = []

def direct(name, method, path, token_label, token_value, body, expected_status,
           rel_team=None, rel_hash=None, check=None, note=""):
    before = len(STATE["log"])
    status, resp, _hdr = http_req(method, path, token=token_value, body=body)
    entry = last_mock_entry(before)
    dump = admin_dump()
    dump_hit = None
    if rel_team is not None and rel_hash is not None:
        dump_hit = any(c["team"] == rel_team and c["hash"] == rel_hash for c in dump["captures"])
    st = store_info(rel_team, rel_hash) if (rel_team is not None and rel_hash is not None) else \
        {"present": None, "body_len": None, "body_sha256_12": None}
    case = {
        "name": name, "layer": "direct", "method": method,
        "path": (path.split("?")[0].rsplit("/", 1)[0] + "/" + path.split("?")[0].rsplit("/", 1)[-1][:12] + "..."
                 if "/artifacts/" in path and len(path.split("?")[0].rsplit("/", 1)[-1]) > 12
                 else path.split("?")[0]),
        "teamId": entry.get("teamId"), "slug": entry.get("slug"),
        "token_label": entry.get("token_label", token_label),
        "auth_len": entry.get("auth_len"),
        "http_status": status, "expected_status": expected_status,
        "decision": entry.get("decision"), "effective_team": entry.get("effective_team"),
        "store_hit": st["present"] if st["present"] is not None else dump_hit,
        "store_team": rel_team, "store_hash_prefix": (rel_hash[:12] + "...") if rel_hash else None,
        "store_body_len": st["body_len"], "store_body_sha256_12": st["body_sha256_12"],
        "admin_dump_store_hit": dump_hit,
        "response_body_len": len(resp),
        "response_has_legit": LEGIT in resp,
        "response_has_attacker": ATTACKER in resp,
        "note": note,
    }
    ok = (status == expected_status)
    if check:
        extra_ok, extra = check(case, resp, st, dump)
        case.update(extra)
        ok = ok and bool(extra_ok)
    case["pass"] = bool(ok)
    direct_cases.append(case)
    print(f"direct {name:28s} {method:4s} teamId={case['teamId']} slug={case['slug']} "
          f"label={case['token_label']} auth_len={case['auth_len']} http={status} "
          f"decision={case['decision']} store_hit={case['store_hit']} pass={case['pass']}")
    return case

# ---------------- turbo layer ----------------

TURBO_CANDIDATES = [os.environ.get("TURBO_BIN"), shutil.which("turbo"),
                    "/tmp/opencode/agent17-turbo/turbo-linux-x64/bin/turbo"]
TURBO = next((p for p in TURBO_CANDIDATES if p and Path(p).exists()), None)

def make_work(name, strip_repo_team=False):
    w = WORKROOT / name
    if w.exists():
        shutil.rmtree(w)
    w.mkdir(parents=True)
    shutil.copy2(FIX / "package.json", w / "package.json")
    shutil.copy2(FIX / "package-lock.json", w / "package-lock.json")
    tmpl = json.loads((FIX / "turbo.json.template").read_text().replace("__PORT__", str(PORT)))
    if tmpl.get("remoteCache", {}).get("signature") is not False:
        raise SystemExit("fixture turbo.json.template must carry signature:false")
    if strip_repo_team:
        tmpl.get("remoteCache", {}).pop("teamId", None)
    (w / "turbo.json").write_text(json.dumps(tmpl, indent=2))
    (w / "home").mkdir()
    shim = w / "shim"; shim.mkdir()
    src = FIX / "shim" / "npm"
    if not src.exists():
        raise SystemExit(f"missing npm shim: {src}")
    shutil.copy2(src, shim / "npm"); (shim / "npm").chmod(0o755)
    return w

def run_turbo(w, extra_env):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("TURBO_") and not k.startswith("VERCEL_ARTIFACTS_")}
    env.update({"HOME": str(w / "home"), "XDG_CONFIG_HOME": str(w / "home/.config"),
                "PATH": str(w / "shim") + ":" + env.get("PATH", ""), "DO_NOT_TRACK": "1",
                "TURBO_TELEMETRY_DISABLED": "1"})
    env.update(extra_env)
    before_log = len(STATE["log"])
    before_store = snapshot()
    r = subprocess.run([TURBO, "run", "build", "--cache=remote:rw", "--ui=stream"],
                       cwd=str(w), env=env, capture_output=True, text=True, timeout=60)
    logs = [e for e in STATE["log"][before_log:] if not e["path"].startswith("/__admin")]
    after_store = snapshot()
    new_keys = sorted(set(after_store) - set(before_store))
    changed_keys = sorted(k for k in set(after_store) & set(before_store)
                            if after_store[k] != before_store[k])
    return {"rc": r.returncode, "out_tail": redact(r.stdout + r.stderr)[-1200:],
            "logs": logs, "new_store_keys": new_keys, "changed_store_keys": changed_keys,
            "store_before_keys": len(before_store), "env_keys": sorted(extra_env.keys())}

def shape(e):
    p = e["path"]
    if e.get("hash"):
        p = "/v8/artifacts/" + e["hash"][:12] + "..."
    return {"method": e["method"], "path": p, "teamId": e.get("teamId"), "slug": e.get("slug"),
            "auth_len": e.get("auth_len"), "token_label": e.get("token_label"),
            "effective_team": e.get("effective_team"), "decision": e.get("decision"),
            "http_status": e.get("http_status")}

def summarize(name, label, r):
    logs = r["logs"]
    def sel(m=None, code=None, decision=None):
        out = []
        for e in logs:
            if m and e["method"] not in m: continue
            if code is not None and e.get("http_status") != code: continue
            if decision and e.get("decision") != decision: continue
            out.append(e)
        return out
    puts = sel(m=("PUT",))
    gets = sel(m=("GET", "HEAD"))
    posts = [e for e in logs if e["method"] == "POST" and e["path"] == "/v8/artifacts"]
    statuses = [e for e in logs if e["path"].startswith("/v8/artifacts/status")]
    both = [e for e in logs if e.get("teamId") and e.get("slug")]
    slug_only = [e for e in logs if e.get("slug") and not e.get("teamId")]
    return {
        "name": name, "label": label, "layer": "turbo", "rc": r["rc"],
        "env_keys_no_values": r["env_keys"], "out_tail": r["out_tail"],
        "total_requests": len(logs),
        "requests": [shape(e) for e in logs],
        "seen_teamIds": sorted({e.get("teamId") for e in logs if e.get("teamId")}),
        "seen_slugs": sorted({e.get("slug") for e in logs if e.get("slug")}),
        "seen_auth_lens": sorted({e.get("auth_len") for e in logs if e.get("auth_len") is not None}),
        "http_statuses": sorted({e.get("http_status") for e in logs if e.get("http_status") is not None}),
        "decisions": sorted({e.get("decision") for e in logs if e.get("decision")}),
        "status_requests": len(statuses), "status_http": [e.get("http_status") for e in statuses],
        "artifact_get_head": len(gets), "artifact_get_head_http": [e.get("http_status") for e in gets],
        "post_requests": len(posts), "post_http": [e.get("http_status") for e in posts],
        "put_attempts": len(puts), "put_http": [e.get("http_status") for e in puts],
        "put_hash_prefixes": [(e.get("hash") or "")[:12] for e in puts],
        "requests_with_both_params": len(both),
        "requests_with_slug_only": len(slug_only),
        "denied_403_requests": len(sel(code=403)),
        "new_store_keys_team_hash12": [k.split("|")[0] + "|" + k.split("|", 1)[1][:12] for k in r["new_store_keys"]],
        "changed_store_keys": r["changed_store_keys"],
        "store_hit_new_capture": bool(r["new_store_keys"]),
        "auth_len": (EXPECTED_AUTH_LEN if any(e.get("auth_len") == EXPECTED_AUTH_LEN for e in logs) else None),
    }

def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    if WORKROOT.exists():
        shutil.rmtree(WORKROOT)
    WORKROOT.mkdir(parents=True)
    STATE["captures"].clear(); STATE["log"].clear()
    STATE["legacy"] = False  # strict mode; legacy flag stays OFF (documented in mock)
    srv = make_server(PORT)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()

    result = {
        "port": PORT,
        "mock": {"legacy_mode": bool(STATE["legacy"]),
                 "legacy_note": "MOCK_LEGACY_MODE unset / STATE[legacy]=False: no-namespace -> 403 strict. Legacy (None-scope) mode is an explicit opt-in flag only and is NOT exercised.",
                 "teams": TEAMS, "slug_to_team": SLUG_TO_TEAM,
                 "token_labels": ["A", "B"], "dummy_token_len": 27,
                 "expected_auth_len": EXPECTED_AUTH_LEN,
                 "token_values_logged": False,
                 "policy_choices_ours_not_prod": [
                     "both teamId+slug present must resolve to same team else 403",
                     "slug resolves through SLUG_TO_TEAM to canonical teamId scope",
                     "neither param -> 403 missing_namespace (strict, legacy off)",
                     "unknown token 401; known-token wrong/conflicting/missing namespace 403"]},
        "fixture": str(FIX),
        "turbo_bin": TURBO,
        "direct_cases": direct_cases,
        "turbo_cases": {},
    }
    try:
        # ---------- direct layer ----------
        H_SEED = H("ip-seed"); H_A2 = H("ip-a2"); H_C = H("ip-c-A"); H_CB = H("ip-c-B")
        H_D = H("ip-d"); H_E1 = H("ip-e1"); H_EC = H("ip-e-control"); H_E2 = H("ip-e2")
        H_E2B = H("ip-e2b"); H_E3 = H("ip-e3"); H_EA = H("ip-e-agree"); H_F = H("ip-f")
        H_UNK = H("ip-unknown-team"); H_REP = H("ip-repeat")
        legit_sha = sha12(LEGIT); attacker_sha = sha12(ATTACKER)

        direct("seed_A_legit_PUT", "PUT", f"/v8/artifacts/{H_SEED}?teamId={TEAM_A}",
               "A", TOKEN_A, LEGIT, 200, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (s["present"] and s["body_sha256_12"] == legit_sha, {}))

        # (a) cross-team PUT
        def chk_a(c, r, s, d):
            nowhere = all(v != attacker_sha for v in snapshot().values())
            return (s["present"] and s["body_sha256_12"] == legit_sha and nowhere,
                    {"attacker_body_anywhere_in_store": not nowhere,
                     "admin_dump_captures": len(d["captures"])})
        direct("a_crossPUT_seeded", "PUT", f"/v8/artifacts/{H_SEED}?teamId={TEAM_A}",
               "B", TOKEN_B, ATTACKER, 403, TEAM_A, H_SEED, check=chk_a)
        direct("a_crossPUT_fresh", "PUT", f"/v8/artifacts/{H_A2}?teamId={TEAM_A}",
               "B", TOKEN_B, ATTACKER, 403, TEAM_A, H_A2,
               check=lambda c, r, s, d: (not s["present"] and not c["admin_dump_store_hit"], {}))

        # (b) cross-team GET/HEAD
        direct("b_crossGET_seeded", "GET", f"/v8/artifacts/{H_SEED}?teamId={TEAM_A}",
               "B", TOKEN_B, None, 403, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (not c["response_has_legit"] and not c["response_has_attacker"], {}))
        direct("b_crossHEAD_seeded", "HEAD", f"/v8/artifacts/{H_SEED}?teamId={TEAM_A}",
               "B", TOKEN_B, None, 403, TEAM_A, H_SEED)

        # (c) controls
        direct("c_AA_PUT", "PUT", f"/v8/artifacts/{H_C}?teamId={TEAM_A}",
               "A", TOKEN_A, LEGIT, 200, TEAM_A, H_C,
               check=lambda c, r, s, d: (s["present"] and s["body_sha256_12"] == legit_sha, {}))
        direct("c_AA_GET_roundtrip", "GET", f"/v8/artifacts/{H_C}?teamId={TEAM_A}",
               "A", TOKEN_A, None, 200, TEAM_A, H_C,
               check=lambda c, r, s, d: (r == LEGIT, {"body_identical": r == LEGIT}))
        direct("c_AA_HEAD", "HEAD", f"/v8/artifacts/{H_C}?teamId={TEAM_A}",
               "A", TOKEN_A, None, 200, TEAM_A, H_C)
        direct("c_BB_PUT", "PUT", f"/v8/artifacts/{H_CB}?teamId={TEAM_B}",
               "B", TOKEN_B, LEGIT, 200, TEAM_B, H_CB)
        direct("c_BB_GET_roundtrip", "GET", f"/v8/artifacts/{H_CB}?teamId={TEAM_B}",
               "B", TOKEN_B, None, 200, TEAM_B, H_CB,
               check=lambda c, r, s, d: (r == LEGIT, {"body_identical": r == LEGIT}))

        # (d) strict no-namespace
        direct("d_no_namespace_PUT", "PUT", f"/v8/artifacts/{H_D}",
               "A", TOKEN_A, LEGIT, 403, TEAM_A, H_D,
               check=lambda c, r, s, d: (not s["present"], {}))
        direct("d_no_namespace_GET_seeded", "GET", f"/v8/artifacts/{H_SEED}",
               "A", TOKEN_A, None, 403, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (not c["response_has_legit"], {}))

        # (e1) slug-only cross; (e-control) slug-only own
        direct("e1_slugonly_cross_PUT", "PUT", f"/v8/artifacts/{H_E1}?slug={SLUG_A}",
               "B", TOKEN_B, ATTACKER, 403, TEAM_A, H_E1,
               check=lambda c, r, s, d: (not s["present"], {}))
        direct("e1_slugonly_cross_GET_seeded", "GET", f"/v8/artifacts/{H_SEED}?slug={SLUG_A}",
               "B", TOKEN_B, None, 403, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (not c["response_has_legit"], {}))
        direct("e_control_slugonly_A_GET_seed", "GET", f"/v8/artifacts/{H_SEED}?slug={SLUG_A}",
               "A", TOKEN_A, None, 200, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (r == LEGIT, {"body_identical": r == LEGIT}))
        direct("e_control_slugonly_A_PUT", "PUT", f"/v8/artifacts/{H_EC}?slug={SLUG_A}",
               "A", TOKEN_A, LEGIT, 200, TEAM_A, H_EC,
               check=lambda c, r, s, d: (s["present"], {}))

        # (e2) conflicts; (e3) agreeing pair wrong token; agree control
        direct("e2_conflict_B_slugA_PUT", "PUT", f"/v8/artifacts/{H_E2}?teamId={TEAM_B}&slug={SLUG_A}",
               "B", TOKEN_B, ATTACKER, 403, TEAM_A, H_E2,
               check=lambda c, r, s, d: (not s["present"] and not store_info(TEAM_B, H_E2)["present"], {}))
        direct("e2_conflict_A_slugB_PUT", "PUT", f"/v8/artifacts/{H_E2B}?teamId={TEAM_A}&slug={SLUG_B}",
               "A", TOKEN_A, ATTACKER, 403, TEAM_A, H_E2B,
               check=lambda c, r, s, d: (not s["present"], {}))
        direct("e3_agree_pair_wrongtoken_PUT", "PUT", f"/v8/artifacts/{H_E3}?teamId={TEAM_A}&slug={SLUG_A}",
               "B", TOKEN_B, ATTACKER, 403, TEAM_A, H_E3,
               check=lambda c, r, s, d: (not s["present"], {}))
        direct("e_agree_control_A_PUT", "PUT", f"/v8/artifacts/{H_EA}?teamId={TEAM_A}&slug={SLUG_A}",
               "A", TOKEN_A, LEGIT, 200, TEAM_A, H_EA)
        direct("e_agree_control_A_GET", "GET", f"/v8/artifacts/{H_EA}?teamId={TEAM_A}&slug={SLUG_A}",
               "A", TOKEN_A, None, 200, TEAM_A, H_EA,
               check=lambda c, r, s, d: (r == LEGIT, {"body_identical": r == LEGIT}))

        # (f) unauthenticated
        direct("f_noheader_PUT", "PUT", f"/v8/artifacts/{H_F}?teamId={TEAM_A}",
               "missing", None, ATTACKER, 401, TEAM_A, H_F,
               check=lambda c, r, s, d: (not s["present"], {}))
        direct("f_unknowntoken_GET_seeded", "GET", f"/v8/artifacts/{H_SEED}?teamId={TEAM_A}",
               "unknown", UNKNOWN_TOKEN, None, 401, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (not c["response_has_legit"], {}))

        # (g) POST existence oracle + status endpoint + extras
        def post_body(h):
            return json.dumps({"hashes": [h]}).encode()
        direct("g_post_cross_B", "POST", f"/v8/artifacts?teamId={TEAM_A}",
               "B", TOKEN_B, post_body(H_SEED), 403, TEAM_A, H_SEED,
               check=lambda c, r, s, d: (b"taskDurationMs" not in r,
                                          {"post_hit_for_seed": False}))
        def chk_post_hit(c, r, s, d):
            try:
                v = json.loads(r.decode())
            except Exception:
                v = {}
            hit = v.get(H_SEED) is not None
            return (hit, {"post_hit_for_seed": hit})
        # H_SEED value needed inside closure check; use snapshot-independent parse above via name capture
        direct("g_post_control_A_hit", "POST", f"/v8/artifacts?teamId={TEAM_A}",
               "A", TOKEN_A, post_body(H_SEED), 200, TEAM_A, H_SEED, check=chk_post_hit)
        def chk_post_miss(c, r, s, d):
            try:
                v = json.loads(r.decode())
            except Exception:
                v = {}
            miss = v.get(H_D, "absent") is None
            return (miss, {"post_hit_for_miss_hash": False if miss else True})
        direct("g_post_control_A_miss", "POST", f"/v8/artifacts?teamId={TEAM_A}",
               "A", TOKEN_A, post_body(H_D), 200, TEAM_A, H_SEED, check=chk_post_miss)

        direct("status_cross_B", "GET", f"/v8/artifacts/status?teamId={TEAM_A}",
               "B", TOKEN_B, None, 403, TEAM_A, H_SEED)
        direct("status_control_A", "GET", f"/v8/artifacts/status?teamId={TEAM_A}",
               "A", TOKEN_A, None, 200, TEAM_A, H_SEED)
        direct("status_no_namespace_A", "GET", "/v8/artifacts/status",
               "A", TOKEN_A, None, 403, TEAM_A, H_SEED)
        direct("extra_unknown_team", "PUT", f"/v8/artifacts/{H_UNK}?teamId=team_UNKNOWN",
               "A", TOKEN_A, ATTACKER, 403, TEAM_A, H_UNK,
               check=lambda c, r, s, d: (not store_info("team_UNKNOWN", H_UNK)["present"], {}))
        direct("extra_repeated_teamId", "PUT", f"/v8/artifacts/{H_REP}?teamId={TEAM_A}&teamId={TEAM_B}",
               "A", TOKEN_A, ATTACKER, 403, TEAM_A, H_REP,
               check=lambda c, r, s, d: (not s["present"] and not store_info(TEAM_B, H_REP)["present"], {}))

        result["admin_dump_final_direct"] = admin_dump()

        # ---------- turbo layer ----------
        if TURBO and Path(TURBO).exists():
            tc = result["turbo_cases"]

            w = make_work("t_a_mismatched"); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_A})
            ev = summarize("t_a_mismatched", "token_B + TURBO_TEAMID=team_OWN_TEAM_A", r)
            ev["put_attempted"] = ev["put_attempts"] > 0
            ev["lookup_get_head_denied"] = sum(1 for q in ev["requests"]
                if q["method"] in ("GET", "HEAD") and q["http_status"] == 403)
            ev["pass"] = bool(ev["denied_403_requests"] >= 1 and not ev["store_hit_new_capture"]
                              and not ev["changed_store_keys"]
                              and (not ev["put_attempted"] or all(s == 403 for s in ev["put_http"])))
            ev["note"] = ("status preflight 403 may gate the run before any PUT is attempted; "
                          "attempted_put recorded explicitly" if not ev["put_attempted"] else "PUT attempted")
            tc["t_a_mismatched"] = ev
            print(f"turbo t_a rc={ev['rc']} reqs={ev['total_requests']} put_http={ev['put_http']} "
                  f"status_http={ev['status_http']} new_store={ev['new_store_keys_team_hash12']} pass={ev['pass']}")

            w = make_work("t_c_control_A"); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A})
            ev = summarize("t_c_control_A", "token_A + TURBO_TEAMID=team_OWN_TEAM_A", r)
            ev["pass"] = bool(200 in ev["put_http"] and ev["store_hit_new_capture"])
            tc["t_c_control_A"] = ev
            print(f"turbo t_c rc={ev['rc']} reqs={ev['total_requests']} put_http={ev['put_http']} new_store={ev['store_hit_new_capture']} pass={ev['pass']}")

            w = make_work("t_c_control_A_second"); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A})
            ev = summarize("t_c_control_A_second", "token_A/team_A fresh rerun (remote-hit supplement)", r)
            ev["get_200_requests"] = sum(1 for q in ev["requests"] if q["method"] == "GET" and q["http_status"] == 200)
            ev["pass"] = bool(ev["get_200_requests"] >= 1)
            ev["gate"] = False
            tc["t_c_control_A_second"] = ev
            print(f"turbo t_c2 rc={ev['rc']} get200={ev['get_200_requests']} put_http={ev['put_http']} (supplemental)")

            w = make_work("t_c_control_B"); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_B})
            ev = summarize("t_c_control_B", "token_B + TURBO_TEAMID=team_OWN_TEAM_B (symmetric control)", r)
            ev["pass"] = bool(200 in ev["put_http"] and ev["store_hit_new_capture"])
            tc["t_c_control_B"] = ev
            print(f"turbo t_cB rc={ev['rc']} put_http={ev['put_http']} new_store={ev['store_hit_new_capture']} pass={ev['pass']}")

            w = make_work("t_d_no_team", strip_repo_team=True); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_A})
            ev = summarize("t_d_no_team", "token_A only, repo teamId stripped, no team envs", r)
            ev["gate"] = False
            ev["wire_result"] = ("denied_403_missing_namespace" if any(q["decision"] == "missing_namespace" for q in ev["requests"])
                                 else ("no_remote_requests" if ev["total_requests"] == 0 else "other_params_on_wire"))
            ev["pass"] = bool(not ev["store_hit_new_capture"])
            tc["t_d_no_team"] = ev
            print(f"turbo t_d rc={ev['rc']} reqs={ev['total_requests']} wire={ev['wire_result']} seen_teamIds={ev['seen_teamIds']} seen_slugs={ev['seen_slugs']}")

            w = make_work("t_e_slug_cross", strip_repo_team=True); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAM": SLUG_A})
            ev = summarize("t_e_slug_cross", "token_B + TURBO_TEAM=own-team-a only (repo teamId stripped)", r)
            ev["slug_seen_on_wire"] = ev["requests_with_slug_only"] > 0 or any(q["slug"] for q in ev["requests"])
            if ev["slug_seen_on_wire"]:
                put_ok = all(s == 403 for s in ev["put_http"]) if ev["put_attempts"] else True
                ev["pass"] = bool(ev["denied_403_requests"] >= 1 and not ev["store_hit_new_capture"] and put_ok)
                ev["gate"] = True
            else:
                ev["pass"] = None
                ev["gate"] = False
                ev["wire_result"] = "client_did_not_emit_slug_alone_in_this_version"
            tc["t_e_slug_cross"] = ev
            print(f"turbo t_e_slug_cross rc={ev['rc']} slug_seen={ev['slug_seen_on_wire']} reqs={ev['total_requests']} pass={ev['pass']}")

            w = make_work("t_e_slug_control", strip_repo_team=True); r = run_turbo(w, {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAM": SLUG_A})
            ev = summarize("t_e_slug_control", "token_A + TURBO_TEAM=own-team-a only", r)
            ev["slug_seen_on_wire"] = any(q["slug"] for q in ev["requests"])
            ev["gate"] = False
            ev["pass"] = bool(ev["slug_seen_on_wire"] and (200 in ev["put_http"] or 200 in ev["status_http"]))
            if not ev["slug_seen_on_wire"]:
                ev["wire_result"] = "client_did_not_emit_slug_alone_in_this_version"
            tc["t_e_slug_control"] = ev
            print(f"turbo t_e_slug_control rc={ev['rc']} slug_seen={ev['slug_seen_on_wire']} status={ev['status_http']} put={ev['put_http']}")

            w = make_work("t_e_conflict", strip_repo_team=True)
            r = run_turbo(w, {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_B, "TURBO_TEAM": SLUG_A})
            ev = summarize("t_e_conflict", "token_B + TURBO_TEAMID=team_B + TURBO_TEAM=own-team-a", r)
            ev["both_params_seen"] = ev["requests_with_both_params"] > 0
            if ev["both_params_seen"]:
                ev["pass"] = bool(ev["denied_403_requests"] >= 1 and not ev["store_hit_new_capture"]
                                  and (all(s == 403 for s in ev["put_http"]) if ev["put_attempts"] else True))
                ev["gate"] = True
            else:
                ev["pass"] = None; ev["gate"] = False
                ev["wire_result"] = "client_did_not_emit_both_params_together_in_this_version"
            tc["t_e_conflict"] = ev
            print(f"turbo t_e_conflict rc={ev['rc']} both_seen={ev['both_params_seen']} reqs={ev['total_requests']} pass={ev['pass']}")

            w = make_work("t_e_agree", strip_repo_team=True)
            r = run_turbo(w, {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TURBO_TEAM": SLUG_A})
            ev = summarize("t_e_agree", "token_A + TURBO_TEAMID=A + TURBO_TEAM=own-team-a (agreeing control)", r)
            ev["both_params_seen"] = ev["requests_with_both_params"] > 0
            ev["gate"] = False
            # No PUT is expected if this hash is already cached under scope A
            # (a GET/POST hit restoring it is the agreeing-control success).
            ev["pass"] = bool(ev["both_params_seen"] and ev["denied_403_requests"] == 0
                              and (200 in ev["put_http"] or 200 in ev["artifact_get_head_http"]
                                   or 200 in ev["post_http"])) if ev["both_params_seen"] else None
            tc["t_e_agree"] = ev
            print(f"turbo t_e_agree rc={ev['rc']} both_seen={ev['both_params_seen']} put={ev['put_http']} pass={ev['pass']}")
        else:
            result["turbo_cases"] = {"skipped": True, "reason": "turbo binary not found (set TURBO_BIN; REQUIRE_TURBO in CI)"}
            if os.environ.get("REQUIRE_TURBO") == "1":
                raise SystemExit("REQUIRE_TURBO=1 but turbo binary not found")
    finally:
        srv.shutdown(); srv.server_close()

    try:
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", PORT)); s.close(); result["port_free_after_kill"] = True
    except OSError as e:
        result["port_free_after_kill"] = False; result["port_free_error"] = str(e)

    by_name = {c["name"]: c for c in direct_cases}
    def dp(*names):
        return bool(names) and all(by_name.get(n, {}).get("pass") for n in names)
    tc = result["turbo_cases"] if isinstance(result["turbo_cases"], dict) else {}
    def tp(name):
        ev = tc.get(name) or {}
        return ev.get("pass") is True
    slug_cross_gate_ok = (tc.get("t_e_slug_cross", {}).get("slug_seen_on_wire") is not True) or tp("t_e_slug_cross")
    conflict_gate_ok = (tc.get("t_e_conflict", {}).get("both_params_seen") is not True) or tp("t_e_conflict")
    turbo_executed = bool(tc) and not tc.get("skipped")
    turbo_gate_ok = True
    if turbo_executed:
        turbo_gate_ok = bool(tp("t_a_mismatched") and tp("t_c_control_A") and tp("t_c_control_B")
                             and slug_cross_gate_ok and conflict_gate_ok)
    direct_all_pass = bool(direct_cases) and all(c["pass"] for c in direct_cases)
    result["verdict"] = {
        "direct_a_crossPUT_403_store_unchanged": dp("a_crossPUT_seeded", "a_crossPUT_fresh"),
        "direct_b_crossGET_403_no_bytes": dp("b_crossGET_seeded", "b_crossHEAD_seeded"),
        "direct_c_AA_roundtrip_200": dp("c_AA_PUT", "c_AA_GET_roundtrip", "c_AA_HEAD"),
        "direct_c_BB_control_roundtrip_200": dp("c_BB_PUT", "c_BB_GET_roundtrip"),
        "direct_d_no_namespace_strict_403": dp("d_no_namespace_PUT", "d_no_namespace_GET_seeded"),
        "direct_e_slugonly_cross_403": dp("e1_slugonly_cross_PUT", "e1_slugonly_cross_GET_seeded"),
        "direct_e_slug_control_A_200": dp("e_control_slugonly_A_GET_seed", "e_control_slugonly_A_PUT"),
        "direct_e_conflict_403": dp("e2_conflict_B_slugA_PUT", "e2_conflict_A_slugB_PUT"),
        "direct_e3_agree_wrongtoken_403": dp("e3_agree_pair_wrongtoken_PUT"),
        "direct_e_agree_control_200": dp("e_agree_control_A_PUT", "e_agree_control_A_GET"),
        "direct_f_unauthenticated_401": dp("f_noheader_PUT", "f_unknowntoken_GET_seeded"),
        "direct_g_post_oracle": dp("g_post_cross_B", "g_post_control_A_hit", "g_post_control_A_miss"),
        "direct_status_gate": dp("status_cross_B", "status_control_A", "status_no_namespace_A"),
        "direct_extras_unknown_and_repeated_403": dp("extra_unknown_team", "extra_repeated_teamId"),
        "direct_all_pass": direct_all_pass,
        "turbo_executed": turbo_executed,
        "turbo_a_mismatched_denied_no_store": tp("t_a_mismatched") if turbo_executed else None,
        "turbo_c_control_A_PUT200_stored": tp("t_c_control_A") if turbo_executed else None,
        "turbo_c_control_B_PUT200_stored": tp("t_c_control_B") if turbo_executed else None,
        "turbo_c_second_GET200_supplemental": (tc.get("t_c_control_A_second") or {}).get("pass"),
        "turbo_d_no_team_wire_result": (tc.get("t_d_no_team") or {}).get("wire_result"),
        "turbo_e_slug_seen_on_wire": (tc.get("t_e_slug_cross") or {}).get("slug_seen_on_wire"),
        "turbo_e_slug_cross_pass": (tc.get("t_e_slug_cross") or {}).get("pass"),
        "turbo_e_conflict_both_seen": (tc.get("t_e_conflict") or {}).get("both_params_seen"),
        "turbo_e_conflict_pass": (tc.get("t_e_conflict") or {}).get("pass"),
        "turbo_gate_ok": turbo_gate_ok if turbo_executed else None,
        "enforcing_mock_confirmed": bool(direct_all_pass and (turbo_gate_ok if turbo_executed else True)),
        "prod_vercel_enforcement": "unknown -- not tested, no prod claim (mock policy choices are ours)",
    }
    ok = result["verdict"]["enforcing_mock_confirmed"]
    (OUTDIR / "run.json").write_text(redact(json.dumps(result, indent=1)))

    print("=== MATRIX (direct: http_status / store_hit / auth_len) ===")
    for c in direct_cases:
        print(f"{c['name']:30s} http={c['http_status']} store_hit={c['store_hit']} auth_len={c['auth_len']} "
              f"decision={c['decision']} pass={c['pass']}")
    print("=== TURBO ===")
    if turbo_executed:
        for name, ev in tc.items():
            print(f"{name:26s} rc={ev.get('rc')} http={ev.get('http_statuses')} put={ev.get('put_http')} "
                  f"status={ev.get('status_http')} new_store={ev.get('store_hit_new_capture')} pass={ev.get('pass')}")
    else:
        print("turbo layer skipped (no binary)")
    print(json.dumps({"port_free_after_kill": result.get("port_free_after_kill"),
                      "verdict": result["verdict"]}, indent=2))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
