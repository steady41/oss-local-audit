#!/usr/bin/env python3
"""IO-TURBO-HASHCI: CI check of Turborepo task-hash learnability (agent44 SS3).

Reuses the HP2 tests-turbo fixture (package.json/lock, npm shim,
turbo.json.template remoteCache.signature=false) and the IF loopback mock
(mock_server.py here: per request it logs teamId/slug and the Authorization
header LENGTH only, captures PUT bodies keyed by artifact hash).

Question (agent44 SS3 / agent36 SS3.1): is the task hash a deterministic
function of public inputs alone -- input files + hashed env pairs +
dependency/global hashes -- such that an attacker cloning the public fixture
recomputes the victim hash locally (then needs only *some* token plus that
hash, IF a server trusts the team param)? Agent43 already showed the hash
prefix identical across token/team changes; this probe adds the missing
sensitivity controls in one factorial design.

Fixture delta vs HP2 (deliberate, per brief): the HP2 build task declared
no `env` and no `inputs` (omitted inputs = hash everything in the package,
turborepo-types TaskInputs doc). Here the copied turbo.json.template adds
`"env": ["TESTVAR"]` to build so a declared hashed env var exists, and the
probe writes a dedicated `input.txt` (fixture/input.txt baseline) in every
fresh workdir so run D changes exactly one input file's content. Everything
else is byte-identical to HP2/IF. Because TESTVAR is declared in ALL runs,
run E differs from run A by the env *value* alone, not by the declaration.

Runs (fresh workdir + isolated HOME each; mock in learn mode throughout:
GET/HEAD always 404 miss, PUT captured -- so every run PUTs its artifact
and the PUT path hash is the recorded task hash):

  A baseline        TESTVAR=alpha, token=A*27,  team=team_OWN_TEAM_A, input v1
  B other temp dir  as A, but workdir nested/deeper/runB (different abs path)
  C auth changed    TESTVAR=alpha, token=B*31,  team=team_OWN_TEAM_B, input v1
  D input changed   as A, except input.txt content v2
  E env changed     as A, except TESTVAR=beta (same length as alpha)
  F port diagnostic as A, except turbo.json apiUrl port = secondary mock port
                    (diagnostic only, not gated: rounds 1-2 used an ephemeral
                    free port substituted into turbo.json, and the A prefix
                    differed across jobs while within-job A==B==C held. F
                    tests whether the port string in turbo.json -- a hashed
                    package file -- is what moved across jobs. Ports are now
                    fixed (48123 primary / 48124 secondary, recorded in
                    run.json) so future reruns are cross-job comparable.)

Gates: A PUT captured; B == A; C == A (auth env not hashed); D != A;
E != A; every run rc==0 with exactly one distinct artifact hash among its
GET/HEAD/PUT requests. Full hashes are compared in memory only: run.json,
stdout and the step summary carry hash PREFIXES (12 hex) + lengths and
token/testvar/message LENGTHS, never values. Dummy tokens/testvars are
letter/digit-run expressions in this source; values are redacted from all
output. Prod Vercel is not contacted; this proves client hash composition
for the public-fixture class, not server enforcement (agent44 SS2).

Env: TURBO_BIN, TURBO_HASHCI_WORK, TURBO_HASHCI_OUT.
Exit 0 iff all gates pass.
"""
import hashlib, json, os, re, shutil, socket, subprocess, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_server import STATE, make_server  # noqa: E402

TURBO = os.environ.get("TURBO_BIN") or shutil.which("turbo") or "/tmp/opencode/agent17-turbo/turbo-linux-x64/bin/turbo"
BASE = Path(__file__).resolve().parent
FIX = BASE / "fixture"
WORKROOT = Path(os.environ.get("TURBO_HASHCI_WORK", "/tmp/turbo-hashci-work"))
OUTDIR = Path(os.environ.get("TURBO_HASHCI_OUT", str(BASE / "outputs")))

TEAM_A = "team_OWN_TEAM_A"
TEAM_B = "team_OWN_TEAM_B"
TOKEN_A = "A" * 27   # auth_len 34 on the wire
TOKEN_B = "B" * 31   # auth_len 38; changed length proves the auth env changed
TESTVAR_A = "alpha0000001"  # dummy public value, len 12 (value never logged)
TESTVAR_B = "beta00000001"   # same length, different value
INPUT_V1 = (FIX / "input.txt").read_text() if (FIX / "input.txt").exists() else "input-v1-content\n"
INPUT_V2 = "input-v2-content\n"

# name, workdir relpath under WORKROOT, isolated variable, env, input content
SCENARIOS = [
    {"name": "A_baseline", "rel": "runA", "isolated": "baseline",
     "env": {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TESTVAR": TESTVAR_A},
     "testvar_label": "alpha", "input": INPUT_V1, "input_label": "v1"},
    {"name": "B_other_dir", "rel": "nested/deeper/runB", "isolated": "workdir absolute path/depth",
     "env": {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TESTVAR": TESTVAR_A},
     "testvar_label": "alpha", "input": INPUT_V1, "input_label": "v1"},
    {"name": "C_auth_changed", "rel": "runC", "isolated": "TURBO_TOKEN + TURBO_TEAMID changed",
     "env": {"TURBO_TOKEN": TOKEN_B, "TURBO_TEAMID": TEAM_B, "TESTVAR": TESTVAR_A},
     "testvar_label": "alpha", "input": INPUT_V1, "input_label": "v1"},
    {"name": "D_input_changed", "rel": "runD", "isolated": "input.txt content changed (v1->v2)",
     "env": {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TESTVAR": TESTVAR_A},
     "testvar_label": "alpha", "input": INPUT_V2, "input_label": "v2"},
    {"name": "E_env_changed", "rel": "runE", "isolated": "TESTVAR value changed (alpha->beta, same len)",
     "env": {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TESTVAR": TESTVAR_B},
     "testvar_label": "beta", "input": INPUT_V1, "input_label": "v1"},
    {"name": "F_port_changed", "rel": "runF", "isolated": "turbo.json apiUrl port only (secondary mock)",
     "env": {"TURBO_TOKEN": TOKEN_A, "TURBO_TEAMID": TEAM_A, "TESTVAR": TESTVAR_A},
     "testvar_label": "alpha", "input": INPUT_V1, "input_label": "v1", "port2": True},
]
CORE_NAMES = ["A_baseline", "B_other_dir", "C_auth_changed", "D_input_changed", "E_env_changed"]

SECRETS = [TOKEN_A, TOKEN_B, TESTVAR_A, TESTVAR_B]


def redact(s):
    if not s:
        return s
    for t in SECRETS:
        s = s.replace(t, "[DUMMY_REDACTED]")
    # Any full-length hex hash (40=task hash, 64=sha256) -> prefix only.
    s = re.sub(r"\b[0-9a-f]{64}\b", lambda m: m.group(0)[:12] + "...", s)
    s = re.sub(r"\b[0-9a-f]{40}\b", lambda m: m.group(0)[:12] + "...", s)
    return s


def _bindable(port):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port)); return True
    except OSError:
        return False
    finally:
        s.close()


def pick_port_pair():
    # Fixed ports first (deterministic across jobs/runners): the port number
    # is substituted into turbo.json, a hashed package file, so an ephemeral
    # port makes the task hash differ across jobs (see F diagnostic).
    for base in (48123, 49123, 50123):
        if _bindable(base) and _bindable(base + 1):
            return base, base + 1
    raise SystemExit("no free fixed port pair in (48123, 49123, 50123)")


PORT, PORT2 = pick_port_pair()


def check_fixture():
    for name in ("package.json", "package-lock.json", "turbo.json.template", "input.txt"):
        if not (FIX / name).exists():
            raise SystemExit(f"missing fixture file: {FIX / name}")
    tmpl = json.loads((FIX / "turbo.json.template").read_text().replace("__PORT__", "0"))
    build = tmpl.get("tasks", {}).get("build", {})
    if build.get("env") != ["TESTVAR"]:
        raise SystemExit(f"fixture build.env must be ['TESTVAR'], got {build.get('env')}")
    if tmpl.get("remoteCache", {}).get("signature") is not False:
        raise SystemExit("fixture turbo.json.template must carry remoteCache.signature=false")
    return {"build_env": build.get("env"), "build_inputs_declared": build.get("inputs"),
            "remoteCache_signature": tmpl["remoteCache"].get("signature")}


def make_work(rel, input_content, port):
    w = WORKROOT / rel
    if w.exists():
        shutil.rmtree(w)
    w.mkdir(parents=True)
    shutil.copy2(FIX / "package.json", w / "package.json")
    shutil.copy2(FIX / "package-lock.json", w / "package-lock.json")
    (w / "turbo.json").write_text((FIX / "turbo.json.template").read_text().replace("__PORT__", str(port)))
    (w / "input.txt").write_text(input_content)
    (w / "home").mkdir()
    shim = w / "shim"; shim.mkdir()
    src = FIX / "shim" / "npm"
    if not src.exists():
        raise SystemExit(f"missing npm shim: {src}")
    shutil.copy2(src, shim / "npm")
    (shim / "npm").chmod(0o755)
    return w


def run_turbo(w, extra_env):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("TURBO_") and not k.startswith("VERCEL_ARTIFACTS_")
           and k != "TESTVAR"}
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
            "slug": e.get("slug"), "auth_len": e.get("auth_len")}


def main():
    fixture_info = check_fixture()
    out_tail_cap = 800
    OUTDIR.mkdir(parents=True, exist_ok=True)
    if WORKROOT.exists():
        shutil.rmtree(WORKROOT)
    WORKROOT.mkdir(parents=True)
    srv = make_server(PORT)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    srv2 = make_server(PORT2)  # secondary mock for F port diagnostic (shared STATE)
    th2 = threading.Thread(target=srv2.serve_forever, daemon=True); th2.start()
    result = {"fixture_info": fixture_info,
              "ports": {"primary": PORT, "secondary_port_variant": PORT2},
              "dummy_teams": {"A": TEAM_A, "B": TEAM_B},
              "token_lens": {"A": len(TOKEN_A), "B": len(TOKEN_B)},
              "testvar_lens": {"alpha": len(TESTVAR_A), "beta": len(TESTVAR_B)},
              "scenarios": {}}
    full_hashes = {}  # in-memory only; never serialized
    try:
        STATE["mode"] = "learn"
        for sc in SCENARIOS:
            w = make_work(sc["rel"], sc["input"], PORT2 if sc.get("port2") else PORT)
            r = run_turbo(w, sc["env"])
            logs = r["log"]
            puts = [e["hash"] for e in logs if e["method"] == "PUT" and e.get("hash")]
            artifacts = [e["hash"] for e in logs
                         if e["method"] in ("GET", "HEAD", "PUT") and e.get("hash")]
            put_hash = puts[0] if puts else None
            if put_hash:
                full_hashes[sc["name"]] = put_hash
            ev = {
                "isolated_variable": sc["isolated"],
                "workdir_relpath": sc["rel"],
                "rc": r["rc"],
                "put_count": len(puts),
                "put_hash_prefix": (put_hash or "")[:12] or None,
                "put_hash_len": len(put_hash) if put_hash else 0,
                "put_hashes_all_same": len(set(puts)) <= 1,
                "distinct_artifact_hashes_in_run": len(set(artifacts)),
                "artifact_hash_prefixes": sorted({h[:12] for h in artifacts}),
                "seen_teamIds": sorted({e.get("teamId") for e in logs if e.get("teamId")}),
                "auth_lens_seen": sorted({e.get("auth_len") for e in logs if e.get("auth_len")}),
                "env_keys_set": sorted(sc["env"].keys()),
                "token_len": len(sc["env"]["TURBO_TOKEN"]),
                "teamId_env": sc["env"]["TURBO_TEAMID"],
                "testvar_label": sc["testvar_label"],
                "testvar_len": len(sc["env"]["TESTVAR"]),
                "input_label": sc["input_label"],
                "input_len": len(sc["input"].encode()),
                "input_sha12": hashlib.sha256(sc["input"].encode()).hexdigest()[:12],
                "requests": [shape_of(e) for e in logs],
                "out_tail": r["out"][-out_tail_cap:],
            }
            ev["captured"] = put_hash is not None
            result["scenarios"][sc["name"]] = ev
    finally:
        srv.shutdown(); srv.server_close()
        srv2.shutdown(); srv2.server_close()
    try:
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", PORT)); s.close(); result["port_free_after_kill"] = True
    except OSError as e:
        result["port_free_after_kill"] = False; result["port_free_error"] = str(e)

    def eq(a, b):
        return bool(full_hashes.get(a) and full_hashes.get(a) == full_hashes.get(b))

    def ne(a, b):
        return bool(full_hashes.get(a) and full_hashes.get(b) and full_hashes.get(a) != full_hashes.get(b))

    sc = result["scenarios"]
    core = {k: sc[k] for k in CORE_NAMES if k in sc}
    all_rc0 = len(core) == len(CORE_NAMES) and all(ev.get("rc") == 0 for ev in core.values())
    all_single = len(core) == len(CORE_NAMES) and all(
        ev.get("captured") and ev.get("put_hashes_all_same")
        and ev.get("distinct_artifact_hashes_in_run") == 1 for ev in core.values())
    result["verdict"] = {
        "hash_prefixes": {k: v.get("put_hash_prefix") for k, v in sc.items()},
        "all_rc0": bool(all_rc0),
        "all_runs_single_artifact_hash": bool(all_single),
        "A_captured": bool(full_hashes.get("A_baseline")),
        "B_eq_A_other_dir_same_inputs": eq("B_other_dir", "A_baseline"),
        "C_eq_A_auth_env_not_hashed": eq("C_auth_changed", "A_baseline"),
        "D_ne_A_input_file_changed": ne("D_input_changed", "A_baseline"),
        "E_ne_A_hashed_env_value_changed": ne("E_env_changed", "A_baseline"),
        "D_ne_E_reported_only": ne("D_input_changed", "E_env_changed"),
        "F_ne_A_port_only_diagnostic": ne("F_port_changed", "A_baseline"),
        "F_captured_diagnostic": bool(full_hashes.get("F_port_changed")),
        "port_free_after_kill": result.get("port_free_after_kill"),
    }
    v = result["verdict"]
    ok = bool(v["A_captured"] and v["B_eq_A_other_dir_same_inputs"]
              and v["C_eq_A_auth_env_not_hashed"] and v["D_ne_A_input_file_changed"]
              and v["E_ne_A_hashed_env_value_changed"] and v["all_rc0"]
              and v["all_runs_single_artifact_hash"])

    (OUTDIR / "run.json").write_text(json.dumps(result, indent=1))

    print("HASH TABLE (hash prefixes only; token/testvar values and lens-only auth)")
    print("scenario | rc | PUT hash | len | token_len | teamId_env | TESTVAR | input | isolated")
    for name, ev in sc.items():
        print(f"{name} | rc={ev['rc']} | {ev['put_hash_prefix']}... | {ev['put_hash_len']} "
              f"| token_len={ev['token_len']} | {ev['teamId_env']} | {ev['testvar_label']}(len={ev['testvar_len']}) "
              f"| {ev['input_label']} sha12={ev['input_sha12']} | {ev['isolated_variable']}")
    print("REQUEST SHAPES (masked)")
    for name, ev in sc.items():
        for q in ev["requests"]:
            print(f"{name} | {q['method']} {q['path']} | teamId={q['teamId']} | slug={q['slug']} | auth_len={q['auth_len']}")
    print(json.dumps({"port_free_after_kill": result.get("port_free_after_kill"), "verdict": v}, indent=2))
    print(f"VERDICT B_eq_A={v['B_eq_A_other_dir_same_inputs']} C_eq_A={v['C_eq_A_auth_env_not_hashed']} "
          f"D_ne_A={v['D_ne_A_input_file_changed']} E_ne_A={v['E_ne_A_hashed_env_value_changed']} ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
