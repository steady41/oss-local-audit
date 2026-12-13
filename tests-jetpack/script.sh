#!/usr/bin/env bash
# GA4-JETPACK-CI: Jetpack RELEASE zip on WP+MySQL, Tier-0 probes disconnected.
# Loopback only for probes (127.0.0.1), curl sent with no cookies, rest_route form.
# Downloads are wordpress.org release zips + wp-cli phar only.
# Dummy Mapbox value is ours (sk.DUMMYGA4); artifacts record only
# served boolean + value length + first 3 chars, never the full dummy.
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WORK="$SCRIPT_DIR/work"
WP_ROOT="$WORK/wordpress"
RESULTS="$SCRIPT_DIR/results.json"
mkdir -p "$WORK" "$SCRIPT_DIR"

DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
DB_NAME="${DB_NAME:-wordpress}"
DB_USER="${DB_USER:-root}"
DB_PASS="${DB_PASS:-rootpw-dummy-local}"
export DB_HOST DB_PORT DB_NAME DB_USER DB_PASS
WP_PORT="${WP_PORT:-8088}"
BASE="http://127.0.0.1:$WP_PORT"
WP_ZIP_URL="${WP_ZIP_URL:-https://wordpress.org/latest.zip}"
JETPACK_ZIP_URL="${JETPACK_ZIP_URL:-https://downloads.wordpress.org/plugin/jetpack.zip}"
WPCLI_URL="${WPCLI_URL:-https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar}"
DUMMY_MAPBOX="${DUMMY_MAPBOX:-sk.DUMMYGA4}"
export DUMMY_MAPBOX
CHALLENGE="$(printf 'a%.0s' $(seq 1 32))"
SERVER_PID=""

log() { printf '[ga4] %s\n' "$*" | head -c 2000; printf '\n'; }

# --- summarizer helper (generated in workdir, never uploaded) ---
cat > "$WORK/summarize.py" <<'PY'
import json, os, sys
results_path, body_path, headers_path, status_s, name, mode = sys.argv[1:7]
dummy = os.environ.get("DUMMY_MAPBOX", "")
def scrub(s):
    if isinstance(s, str):
        if dummy and dummy in s:
            s = s.replace(dummy, "<redacted-dummy>")
        return s[:300]
    return s
try:
    with open(results_path) as f: data = json.load(f)
except Exception:
    data = {}
probes = data.setdefault("probes", {})
rec = {"status": int(status_s) if str(status_s).isdigit() else status_s}
obj = None
try:
    raw = open(body_path, "rb").read()
    rec["body_len"] = len(raw)
    obj = json.loads(raw.decode("utf-8", "replace"))
    rec["is_json"] = True
except Exception:
    rec["is_json"] = False
# Cache-Control header (value only; carries no key material)
rec["cache_control_present"] = False
try:
    for line in open(headers_path, "rb").read().decode("utf-8", "replace").splitlines():
        if line.lower().startswith("cache-control:"):
            rec["cache_control_present"] = True
            rec["cache_control"] = scrub(line.split(":", 1)[1].strip())
            break
except Exception:
    pass
if isinstance(obj, dict):
    rec["top_level_keys"] = sorted(str(k) for k in obj.keys())
    if "code" in obj: rec["code"] = scrub(str(obj.get("code")))
    if "message" in obj and mode != "mapbox": rec["message"] = scrub(str(obj.get("message")))
    if mode == "mapbox":
        rec["service"] = scrub(obj.get("service")) if isinstance(obj.get("service"), str) else obj.get("service")
        rec["source"] = obj.get("service_api_key_source")
        rec["source_field_present"] = "service_api_key_source" in obj
        key = obj.get("service_api_key")
        rec["key_present"] = isinstance(key, str)
        rec["key_len"] = len(key) if isinstance(key, str) else None
        rec["key_prefix3"] = key[:3] if isinstance(key, str) and key else ""
        rec["served_nonempty"] = bool(key) if isinstance(key, str) else False
        rec["served_equals_dummy"] = (key == dummy) if (dummy and isinstance(key, str)) else False
        if "message" in obj: rec["message"] = scrub(str(obj.get("message")))
    if mode == "hello":
        rec["hello"] = scrub(obj.get("hello")) if isinstance(obj.get("hello"), str) else obj.get("hello")
    if mode == "business":
        rec["start_of_week"] = obj.get("start_of_week")
        rec["startOfWeek"] = obj.get("startOfWeek")
        nested = {}
        for k, v in obj.items():
            if isinstance(v, dict): nested[str(k)] = sorted(str(x) for x in v.keys())
        if nested: rec["nested_keys"] = nested
    if mode == "identity":
        rec["has_signed_url_field"] = any("url" in str(k).lower() or "signed" in str(k).lower() for k in obj.keys())
        if isinstance(obj.get("data"), dict):
            rec["data_keys"] = sorted(str(k) for k in obj["data"].keys())
        # Never store any long token-like value; keys/status/code above are the shape.
else:
    rec["top_level_keys"] = []
probes[name] = rec
tmp = results_path + ".tmp"
with open(tmp, "w") as f: json.dump(data, f, indent=2, sort_keys=True)
os.replace(tmp, results_path)
PY

set_meta() {
  # set_meta KEY VALUE  (value read from argv; caller passes only safe scalars)
  python3 - "$RESULTS" "$1" "$2" <<'PY'
import json, os, sys
p, k, v = sys.argv[1], sys.argv[2], sys.argv[3]
try: data = json.load(open(p))
except Exception: data = {}
data.setdefault("meta", {})[k] = v
tmp = p + ".tmp"
with open(tmp, "w") as f: json.dump(data, f, indent=2, sort_keys=True)
os.replace(tmp, p)
PY
}

scrub_results() {
  DUMMY_MAPBOX="$DUMMY_MAPBOX" python3 - "$RESULTS" <<'PY'
import json, os, sys
p = sys.argv[1]; dummy = os.environ.get("DUMMY_MAPBOX", "")
try: data = json.load(open(p))
except Exception: raise SystemExit(0)
text = json.dumps(data, indent=2, sort_keys=True)
if dummy and dummy in text:
    text = text.replace(dummy, "<redacted-dummy>")
    data = json.loads(text)
with open(p, "w") as f: json.dump(data, f, indent=2, sort_keys=True)
PY
}

cleanup_server() {
  if [ -n "${SERVER_PID:-}" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
cleanup_dummy_quiet() {
  if [ -f "$WORK/wp-cli.phar" ] && [ -d "$WP_ROOT" ]; then
    php "$WORK/wp-cli.phar" --path="$WP_ROOT" --allow-root eval \
      'if (class_exists("Jetpack_Options")) { Jetpack_Options::delete_option(array("mapbox_api_key")); } echo "cleanup_done";' \
      >/dev/null 2>&1 || true
  fi
}
trap 'cleanup_dummy_quiet; cleanup_server' EXIT

fatal() {
  log "FATAL: $1"
  set_meta "fatal" "$(printf '%s' "$1" | head -c 500)"
  scrub_results || true
  exit 1
}

# Skeleton results
python3 - "$RESULTS" <<'PY'
import json, sys
data = {"meta": {"harness": "ga4-jetpack-ci", "note": "loopback disconnected; dummy masked to len+prefix3"}, "probes": {}}
with open(sys.argv[1], "w") as f: json.dump(data, f, indent=2, sort_keys=True)
PY

for t in php python3 curl unzip; do
  command -v "$t" >/dev/null 2>&1 || fatal "missing tool: $t"
done
PHP_VER="$(php -r 'echo PHP_VERSION;' 2>/dev/null | head -c 100)"
set_meta "php_version" "$PHP_VER"
set_meta "date_utc" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"

log "downloading WP + Jetpack release zips + wp-cli (wordpress.org / github phar only)"
curl -fsSL --retry 3 -o "$WORK/wordpress.zip" "$WP_ZIP_URL" || fatal "wordpress zip download failed"
curl -fsSL --retry 3 -o "$WORK/jetpack.zip" "$JETPACK_ZIP_URL" || fatal "jetpack zip download failed"
curl -fsSL --retry 3 -o "$WORK/wp-cli.phar" "$WPCLI_URL" || fatal "wp-cli download failed"
rm -rf "$WP_ROOT"
unzip -q -o "$WORK/wordpress.zip" -d "$WORK" || fatal "wordpress unzip failed"
mkdir -p "$WP_ROOT/wp-content/plugins"
unzip -q -o "$WORK/jetpack.zip" -d "$WP_ROOT/wp-content/plugins" || fatal "jetpack unzip failed"
[ -f "$WP_ROOT/wp-content/plugins/jetpack/jetpack.php" ] || fatal "jetpack.php missing after unzip (release zip layout unexpected)"
[ -f "$WP_ROOT/wp-includes/version.php" ] || fatal "wp version.php missing"

WP_VER="$(grep -E '^\$wp_version =' "$WP_ROOT/wp-includes/version.php" | head -n1 | sed -E "s/.*'([^']+)'.*/\1/" | head -c 100)"
JP_VER="$(grep -m1 -E '^[[:space:]]*\*[[:space:]]*Version:' "$WP_ROOT/wp-content/plugins/jetpack/jetpack.php" | awk '{print $NF}' | head -c 100)"
set_meta "wp_version" "$WP_VER"
set_meta "jetpack_version" "$JP_VER"
log "wp=$WP_VER jetpack=$JP_VER php=$PHP_VER"

wpcli() { php "$WORK/wp-cli.phar" --path="$WP_ROOT" --allow-root "$@"; }

log "waiting for MySQL at $DB_HOST:$DB_PORT (db=$DB_NAME user=$DB_USER)"
db_ok=0
i=0
while [ "$i" -lt 30 ]; do
  if DB_HOST="$DB_HOST" DB_PORT="$DB_PORT" DB_NAME="$DB_NAME" DB_USER="$DB_USER" DB_PASS="$DB_PASS" \
     php -r '$c=@mysqli_connect(getenv("DB_HOST"),getenv("DB_USER"),getenv("DB_PASS"),getenv("DB_NAME"),(int)getenv("DB_PORT")); exit($c?0:1);' 2>/dev/null; then
    db_ok=1; break
  fi
  i=$((i+1)); sleep 2
done
[ "$db_ok" = "1" ] || fatal "mysql not reachable after 60s"

ADMIN_PW="$(head -c 18 /dev/urandom | base64 | tr -d '\n' | head -c 24)"
log "wp config create + core install"
wpcli config create --dbname="$DB_NAME" --dbuser="$DB_USER" --dbpass="$DB_PASS" \
  --dbhost="$DB_HOST:$DB_PORT" >"$WORK/wp-config.log" 2>&1 || fatal "wp config create failed: $(tail -c 800 "$WORK/wp-config.log")"
wpcli core install --url="$BASE" --title="GA4 Jetpack Local" --admin_user="admin" \
  --admin_password="$ADMIN_PW" --admin_email="admin@example.invalid" >"$WORK/wp-install.log" 2>&1 \
  || fatal "wp core install failed: $(tail -c 800 "$WORK/wp-install.log")"

log "activating Jetpack (disconnected: no connect, no WP.com account)"
wpcli plugin activate jetpack >"$WORK/wp-activate.log" 2>&1 \
  || fatal "jetpack activate failed: $(tail -c 1200 "$WORK/wp-activate.log")"
JP_ACTIVE="$(wpcli eval 'echo is_plugin_active("jetpack/jetpack.php") ? "1" : "0";' 2>/dev/null | tail -c 100)"
set_meta "jetpack_active" "$JP_ACTIVE"
[ "$JP_ACTIVE" = "1" ] || fatal "jetpack not active after activate"

CONN_INFO="$(wpcli eval '
  $ready = "unknown"; $tok = "unknown";
  if (class_exists("Jetpack") && method_exists("Jetpack", "is_connection_ready")) { $ready = Jetpack::is_connection_ready() ? "1" : "0"; }
  if (class_exists("Jetpack_Options")) { $t = Jetpack_Options::get_option("blog_token"); $tok = (is_string($t) && $t !== "") ? "present" : "empty"; }
  echo "connection_ready=$ready blog_token=$tok";
' 2>/dev/null | tail -c 500)"
printf '%s\n' "$CONN_INFO" | grep -q 'connection_ready=0' && set_meta "is_connection_ready" "0" || set_meta "is_connection_ready" "unknown_or_1"
printf '%s\n' "$CONN_INFO" | grep -q 'blog_token=empty' && set_meta "blog_token_present" "0" || set_meta "blog_token_present" "unknown_or_present"
log "disconnected check: $(printf '%s' "$CONN_INFO" | head -c 300)"

# Router for php -S: static files passthrough, everything else -> index.php
cat > "$WP_ROOT/router.php" <<'PHP'
<?php
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
$file = __DIR__ . $path;
if ($path !== '/' && is_file($file)) { return false; }
require __DIR__ . '/index.php';
PHP

php -S "127.0.0.1:$WP_PORT" -t "$WP_ROOT" "$WP_ROOT/router.php" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
log "server pid=$SERVER_PID base=$BASE"
srv_ok=0; i=0
while [ "$i" -lt 30 ]; do
  code="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --cookie '' --max-time 5 "$BASE/wp-login.php" 2>/dev/null || true)"
  if [ "$code" = "200" ]; then srv_ok=1; break; fi
  i=$((i+1)); sleep 1
done
[ "$srv_ok" = "1" ] || fatal "php server did not answer wp-login 200: $(tail -c 1000 "$WORK/server.log")"

probe() {
  # probe NAME ROUTE MODE [extra k=v ...]
  _name="$1"; _route="$2"; _mode="$3"; shift 3
  _body="$WORK/probe-$_name.json"; _hdr="$WORK/probe-$_name.headers"
  _args=(-s --noproxy '*' --cookie '' --max-time 20 -G "$BASE/" -D "$_hdr" -o "$_body" -w '%{http_code}')
  _args+=(--data-urlencode "rest_route=/wpcom/v2/$_route")
  for _kv in "$@"; do _args+=(--data-urlencode "$_kv"); done
  _status="$(curl "${_args[@]}" 2>/dev/null || echo 000)"
  DUMMY_MAPBOX="$DUMMY_MAPBOX" python3 "$WORK/summarize.py" "$RESULTS" "$_body" "$_hdr" "$_status" "$_name" "$_mode" \
    || log "summarize failed for $_name"
  log "probe $_name status=$_status"
  rm -f "$_body" "$_hdr"
}

log "probe 1a: mapbox BEFORE (expect empty key, record keys+source field name)"
probe mapbox_before "service-api-keys/mapbox" mapbox

log "probe 1b: set grouped mapbox_api_key dummy via Jetpack_Options (len/prefix only in artifacts)"
SET_OUT="$(DUMMY_MAPBOX="$DUMMY_MAPBOX" wpcli eval '
  if (!class_exists("Jetpack_Options")) { echo "err=no_class"; exit; }
  $d = getenv("DUMMY_MAPBOX");
  Jetpack_Options::update_option("mapbox_api_key", $d);
  $v = Jetpack_Options::get_option("mapbox_api_key");
  echo "stored_len=" . (is_string($v) ? strlen($v) : -1) . " stored_prefix3=" . (is_string($v) && $v !== "" ? substr($v, 0, 3) : "");
' 2>/dev/null | tail -c 500)"
printf '%s' "$SET_OUT" | grep -o 'stored_len=[-0-9]*' | head -n1 > "$WORK/stored_len.txt" || true
printf '%s' "$SET_OUT" | grep -o 'stored_prefix3=[^ ]*' | head -n1 > "$WORK/stored_prefix.txt" || true
set_meta "dummy_len" "$(printf '%s' "$DUMMY_MAPBOX" | wc -c | tr -d ' ')"
log "set result: $(cat "$WORK/stored_len.txt" 2>/dev/null) $(cat "$WORK/stored_prefix.txt" 2>/dev/null)"

probe mapbox_after_set "service-api-keys/mapbox" mapbox

log "probe 1c: cleanup grouped option + verify, then re-GET"
wpcli eval 'if (class_exists("Jetpack_Options")) { Jetpack_Options::delete_option(array("mapbox_api_key")); } echo "deleted";' >/dev/null 2>&1 || true
REMAIN_OUT="$(wpcli eval '
  if (!class_exists("Jetpack_Options")) { echo "rem_len=unknown"; exit; }
  $v = Jetpack_Options::get_option("mapbox_api_key");
  echo "rem_len=" . (is_string($v) ? strlen($v) : ($v === false ? 0 : -1));
' 2>/dev/null | tail -c 500)"
if printf '%s' "$REMAIN_OUT" | grep -q 'rem_len=0'; then set_meta "cleanup_ok" "1"; else set_meta "cleanup_ok" "0"; fi
log "cleanup check: $(printf '%s' "$REMAIN_OUT" | grep -o 'rem_len=[-0-9]*' | head -n1)"
probe mapbox_after_cleanup "service-api-keys/mapbox" mapbox

log "probe 2a: comments identity connect, default modules (module may be inactive -> 404)"
probe identity_connect "comments/identity/connect" identity "challenge=$CHALLENGE"

log "probe 2b: try activating Comments module (still disconnected), then re-probe (expect 503 gate)"
MOD_BEFORE="$(wpcli eval 'echo (class_exists("Jetpack") && Jetpack::is_module_active("comments")) ? "1" : "0";' 2>/dev/null | tail -c 100)"
set_meta "comments_module_active_before" "$MOD_BEFORE"
wpcli jetpack module activate comments >"$WORK/module-activate.log" 2>&1 || true
MOD_AFTER_CLI="$(wpcli eval 'echo (class_exists("Jetpack") && Jetpack::is_module_active("comments")) ? "1" : "0";' 2>/dev/null | tail -c 100)"
if [ "$MOD_AFTER_CLI" != "1" ]; then
  wpcli eval '$m = get_option("jetpack_active_modules", array()); if (!is_array($m)) { $m = array(); } if (!in_array("comments", $m, true)) { $m[] = "comments"; update_option("jetpack_active_modules", $m); } echo "merged";' >/dev/null 2>&1 || true
fi
MOD_AFTER="$(wpcli eval 'echo (class_exists("Jetpack") && Jetpack::is_module_active("comments")) ? "1" : "0";' 2>/dev/null | tail -c 100)"
set_meta "comments_module_active_after_attempt" "$MOD_AFTER"
log "comments module before=$MOD_BEFORE after_cli=$MOD_AFTER_CLI after=$MOD_AFTER (activate log tail: $(tail -c 300 "$WORK/module-activate.log" 2>/dev/null))"
probe identity_connect_module_active "comments/identity/connect" identity "challenge=$CHALLENGE"
wpcli eval '$m = get_option("jetpack_active_modules", array()); if (is_array($m)) { $m = array_values(array_diff($m, array("comments"))); update_option("jetpack_active_modules", $m); } echo "removed";' >/dev/null 2>&1 || true
set_meta "comments_module_cleanup_attempted" "1"

log "probe 2c (best-effort): forced in-process dispatch with Comments module manually included"
FORCED_OUT="$(wpcli eval '
  $status = "err"; $code = "err"; $keys = "";
  if (class_exists("Jetpack")) {
    $p = Jetpack::get_module_path("comments");
    if (is_string($p) && $p !== "" && file_exists($p)) { include_once $p; }
  }
  $req = new WP_REST_Request("GET", "/wpcom/v2/comments/identity/connect");
  $req->set_param("challenge", str_repeat("a", 32));
  $res = rest_do_request($req);
  $status = $res->get_status();
  $data = $res->get_data();
  if (is_array($data)) { $keys = implode(",", array_keys($data)); $code = isset($data["code"]) ? (string) $data["code"] : ""; }
  elseif (is_wp_error($data)) { $code = $data->get_error_code(); $keys = "wp_error"; }
  echo "forced_status=" . $status . " forced_code=" . $code . " forced_keys=" . $keys;
' 2>/dev/null | tail -c 1000)"
FORCED_STATUS="$(printf '%s' "$FORCED_OUT" | grep -o 'forced_status=[0-9]*' | head -n1 | cut -d= -f2)"
FORCED_CODE="$(printf '%s' "$FORCED_OUT" | grep -o 'forced_code=[^ ]*' | head -n1 | cut -d= -f2)"
FORCED_KEYS="$(printf '%s' "$FORCED_OUT" | grep -o 'forced_keys=[^ ]*' | head -n1 | cut -d= -f2)"
if [ -n "$FORCED_STATUS" ]; then
  set_meta "identity_forced_status" "$FORCED_STATUS"
  set_meta "identity_forced_code" "$FORCED_CODE"
  set_meta "identity_forced_keys" "${FORCED_KEYS:-}"
else
  set_meta "identity_forced_status" "unparsed"
  log "forced dispatch unparsed (tail: $(printf '%s' "$FORCED_OUT" | tail -c 300))"
fi
log "forced dispatch: status=${FORCED_STATUS:-unparsed} code=${FORCED_CODE:-} keys=${FORCED_KEYS:-}"

log "probe 3a: hello"
probe hello "hello" hello

log "probe 3b: business-hours/localized-week"
probe business_hours_localized_week "business-hours/localized-week" business

scrub_results || true
# Assertions about harness completeness only (endpoint semantics recorded, not gated):
python3 - "$RESULTS" <<'PY'
import json, sys
p = sys.argv[1]
try: data = json.load(open(p))
except Exception: data = {}
probes = data.get("probes", {})
expected = {"mapbox_before","mapbox_after_set","mapbox_after_cleanup","identity_connect","identity_connect_module_active","hello","business_hours_localized_week"}
data.setdefault("meta", {})["probes_collected"] = sorted(expected.intersection(probes.keys()))
data["meta"]["probes_missing"] = sorted(expected.difference(probes.keys()))
with open(p, "w") as f: json.dump(data, f, indent=2, sort_keys=True)
PY
scrub_results || true

cleanup_dummy_quiet
cleanup_server
trap - EXIT

MISSING="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(",".join(d["meta"].get("probes_missing",[])))' "$RESULTS" 2>/dev/null)"
log "results written: $RESULTS"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(d,indent=2,sort_keys=True)[:3500])' "$RESULTS" | head -c 3500; printf '\n'
if [ -n "$MISSING" ]; then
  log "missing probes: $MISSING"
  exit 1
fi
exit 0
