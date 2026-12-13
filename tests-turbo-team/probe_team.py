#!/usr/bin/env python3
"""IF-TURBO-TEAMCI: CI proof of client token<->team composability (agent36 follow-up).

Reuses the HP2 tests-turbo fixture (package.json/lock, npm shim,
turbo.json.template with remoteCache.signature=false) and its loopback mock
(mock_server.py here, extended to log query params + Authorization LENGTH).

Claim tested (client shape only, NO server-enforcement claim):
  The turbo client builds the cache namespace param (?teamId= / ?slug=) and
  the Authorization: Bearer <token> header independently, with no client-side
  check that the token was issued for the named team (agent36 SS3: token and
  team_id come from separate per-key config layers; env-pair logic checks
  presence only). Composing a token nominally for team_B with
  TURBO_TEAMID naming team_A must still emit, on the SAME request,
  Authorization (len>0) together with teamId=<team_A>.

Scenarios (fresh workdir + isolated HOME each, mock records shapes):
  mismatched  TURBO_TOKEN=<dummyB, 27 chars> TURBO_TEAMID=team_OWN_TEAM_A
              (token nominally OWN_TEAM_B, param names OWN_TEAM_A)
  control     TURBO_TOKEN=<same dummyB>      TURBO_TEAMID=team_OWN_TEAM_B
              (matching pair; same auth_len, only the param value changes)
  vercel_owner_only (precedence, reported, non-gating)
              TURBO_TOKEN=<same dummyB> + VERCEL_ARTIFACTS_OWNER=team_OWN_TEAM_A,
              TURBO_TEAMID unset, VERCEL_ARTIFACTS_TOKEN unset.
              Records which teamId source reaches the wire: the lone owner
              (agent33 override-env branch 3) vs repo team_test. Repo
              turbo.json.template carries teamId=team_test + signature=false.

Dummy team values use the `team_` prefix because the client appends teamId
only for `team_`-prefixed values (agent36 SS1, lib.rs:1170); the substrings
OWN_TEAM_A / OWN_TEAM_B are the brief's dummy names. Tokens are dummy
letter-runs; only their length (Bearer len = 7+27 = 34) is ever recorded.

Exit 0 iff mismatched AND control each show >=1 artifact request carrying
auth_len==34 AND the expected teamId together. The vercel_owner_only result
is reported in run.json / logs but does not gate the composability verdict.
Whether a real server would enforce token membership for team_A is
prod-unknown and is NOT claimed here.

Env: TURBO_BIN, TURBO_TEAMCI_WORK, TURBO_TEAMCI_OUT.
"""
import hashlib, json, os, re, shutil, socket, subprocess, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_server import STATE, make_server  # noqa: E402

TURBO = os.environ.get("TURBO_BIN") or shutil.which("turbo") or "/tmp/opencode/agent17-turbo/turbo-linux-x64/bin/turbo"
BASE = Path(__file__).resolve().parent
FIX = BASE / "fixture"
WORKROOT = Path(os.environ.get("TURBO_TEAMCI_WORK", "/tmp/turbo-teamci-work"))
OUTDIR = Path(os.environ.get("TURBO_TEAMCI_OUT", str(BASE / "outputs")))

# Dummy teams (team_ prefix required for the param to be appended at all).
TEAM_A = "team_OWN_TEAM_A"
TEAM_B = "team_OWN_TEAM_B"
REPO_TEAM = "team_test"  # from fixture turbo.json.template (lowest precedence)
# Dummy tokens: 27 chars each, so Authorization header len = len("Bearer ")+27 = 34.
TOKEN_A = "A" * 27
TOKEN_B = "B" * 27  # nominally issued for OWN_TEAM_B
EXPECTED_AUTH_LEN = 34

SCENARIOS = [
    {"name": "mismatched", "label": "token_B + TURBO_TEAMID=team_A (mismatched pair)",
     "token_nominal_team": TEAM_B, "expected_teamId": TEAM_A, "gate": True,
     "env": {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_A}},
    {"name": "control", "label": "token_B + TURBO_TEAMID=team_B (matching pair, control)",
     "token_nominal_team": TEAM_B, "expected_teamId": TEAM_B, "gate": True,
     "env": {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_B}},
    {"name": "vercel_owner_only", "label": "TURBO_TOKEN + VERCEL_ARTIFACTS_OWNER=team_A only (TURBO_TEAMID unset)",
     "token_nominal_team": TEAM_B, "expected_teamId": TEAM_A, "gate": False,
     "env": {"TURBO_TOKEN": TOKEN_B, "VERCEL_ARTIFACTS_OWNER": TEAM_A}},
]


def redact(s):
    if not s:
        return s
    for t in (TOKEN_A, TOKEN_B):
        s = s.replace(t, "[DUMMY_TOKEN_REDACTED]")
    return s


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


PORT = free_port()


def check_fixture():
    for name in ("package.json", "package-lock.json", "turbo.json.template"):
        if not (FIX / name).exists():
            raise SystemExit(f"missing fixture file: {FIX / name}")


def make_work(name):
    w = WORKROOT / name
    if w.exists():
        shutil.rmtree(w)
    w.mkdir(parents=True)
    shutil.copy2(FIX / "package.json", w / "package.json")
    shutil.copy2(FIX / "package-lock.json", w / "package-lock.json")
    (w / "turbo.json").write_text((FIX / "turbo.json.template").read_text().replace("__PORT__", str(PORT)))
    (w / "home").mkdir()
    shim = w / "shim"; shim.mkdir()
    src = FIX / "shim" / "npm"
    if src.exists():
        shutil.copy2(src, shim / "npm")
    else:
        raise SystemExit(f"missing npm shim: {src}")
    (shim / "npm").chmod(0o755)
    return w


def run_turbo(w, extra_env):
    # Strip every inherited turbo/vercel-auth var, then set exactly this
    # scenario's vars (plus HOME/PATH/telemetry plumbing). Nothing here sets
    # TURBO_TEAM (slug), so slug records as absent unless the client adds one.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("TURBO_") and not k.startswith("VERCEL_ARTIFACTS_")}
    env.update({"HOME": str(w / "home"), "XDG_CONFIG_HOME": str(w / "home/.config"),
                "PATH": str(w / "shim") + ":" + env.get("PATH", ""), "DO_NOT_TRACK": "1",
                "TURBO_TELEMETRY_DISABLED": "1"})
    env.update(extra_env)
    before = len(STATE["log"])
    r = subprocess.run([TURBO, "run", "build", "--cache=remote:rw", "--ui=stream"],
                       cwd=str(w), env=env, capture_output=True, text=True, timeout=60)
    return {"rc": r.returncode, "out": redact(r.stdout + r.stderr), "log": STATE["log"][before:]}


def shape_of(e):
    p = e["path"]
    if e.get("hash"):
        p = "/v8/artifacts/" + e["hash"][:12] + "..."
    return {"method": e["method"], "path": p, "teamId": e.get("teamId"),
            "slug": e.get("slug"), "auth_len": e.get("auth_len"), "tag": e.get("tag")}


def evaluate(logs, expected_team):
    def combined(e):
        return e.get("auth_len") == EXPECTED_AUTH_LEN and e.get("teamId") == expected_team
    artifact = [e for e in logs if e.get("hash") and e["method"] in ("GET", "HEAD", "PUT")]
    return {
        "expected_teamId": expected_team,
        "expected_auth_len": EXPECTED_AUTH_LEN,
        "total_requests": len(logs),
        "with_auth_len34": sum(1 for e in logs if e.get("auth_len") == EXPECTED_AUTH_LEN),
        "with_expected_teamId": sum(1 for e in logs if e.get("teamId") == expected_team),
        "combined_any": sum(1 for e in logs if combined(e)),
        "combined_artifact": sum(1 for e in artifact if combined(e)),
        "artifact_requests": len(artifact),
        "seen_teamIds": sorted({e.get("teamId") for e in logs if e.get("teamId")}),
        "seen_methods": sorted({e["method"] for e in logs}),
        "requests": [shape_of(e) for e in logs],
    }


def main():
    check_fixture()
    tmpl = json.loads((FIX / "turbo.json.template").read_text().replace("__PORT__", "0"))
    repo_rc = tmpl.get("remoteCache", {})
    repo_info = {"teamId": repo_rc.get("teamId"), "signature": repo_rc.get("signature")}
    if repo_info["signature"] is not False:
        raise SystemExit(f"fixture turbo.json.template must carry signature:false, got {repo_info}")

    OUTDIR.mkdir(parents=True, exist_ok=True)
    if WORKROOT.exists():
        shutil.rmtree(WORKROOT)
    WORKROOT.mkdir(parents=True)
    srv = make_server(PORT)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    result = {"port": PORT, "turbo_bin": TURBO, "fixture": str(FIX),
              "repo_turbo_json_remoteCache": repo_info,
              "dummy_teams": {"A": TEAM_A, "B": TEAM_B, "repo_template": REPO_TEAM},
              "dummy_token_len": 27, "expected_auth_len": EXPECTED_AUTH_LEN,
              "scenarios": {}}
    try:
        STATE["mode"] = "learn"
        for sc in SCENARIOS:
            w = make_work(sc["name"])
            r = run_turbo(w, sc["env"])
            ev = evaluate(r["log"], sc["expected_teamId"])
            ev.update({"label": sc["label"], "token_nominal_team": sc["token_nominal_team"],
                       "gate": sc["gate"], "env_keys": sorted(sc["env"].keys()),
                       "rc": r["rc"], "out_tail": r["out"][-1200:]})
            ev["pass"] = bool(ev["combined_artifact"] >= 1)
            ev["pass_any_request"] = bool(ev["combined_any"] >= 1)
            result["scenarios"][sc["name"]] = ev
    finally:
        srv.shutdown(); srv.server_close()
    try:
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", PORT)); s.close(); result["port_free_after_kill"] = True
    except OSError as e:
        result["port_free_after_kill"] = False; result["port_free_error"] = str(e)

    sc = result["scenarios"]
    result["verdict"] = {
        "mismatched_pass": bool(sc.get("mismatched", {}).get("pass")),
        "control_pass": bool(sc.get("control", {}).get("pass")),
        "vercel_owner_only_teamId_params": sc.get("vercel_owner_only", {}).get("seen_teamIds"),
        "vercel_owner_only_pass": bool(sc.get("vercel_owner_only", {}).get("pass")),
        "composability_confirmed": bool(sc.get("mismatched", {}).get("pass") and sc.get("control", {}).get("pass")),
    }
    (OUTDIR / "run.json").write_text(json.dumps(result, indent=1))

    print("REQUEST-SHAPE TABLE (auth_len only; teamId/slug are dummy names)")
    print("scenario | method path | teamId | slug | auth_len")
    for name, ev in sc.items():
        for q in ev["requests"]:
            print(f"{name} | {q['method']} {q['path']} | teamId={q['teamId']} | slug={q['slug']} | auth_len={q['auth_len']}")
    print(json.dumps({"port_free_after_kill": result.get("port_free_after_kill"),
                      "verdict": result["verdict"]}, indent=2))
    ok = result["verdict"]["composability_confirmed"]
    print(f"VERDICT mismatched_pass={result['verdict']['mismatched_pass']} "
          f"control_pass={result['verdict']['control_pass']} "
          f"vercel_owner_only_teamIds={result['verdict']['vercel_owner_only_teamId_params']} "
          f"vercel_owner_only_pass={result['verdict']['vercel_owner_only_pass']} ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
