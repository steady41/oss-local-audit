#!/usr/bin/env bash
# IL2-WOO-ADDFIELDS-CI — CI-ONLY script (setup pattern reused from GA3
# tests-woo/run.sh; GA3 files untouched).
# Creates a throwaway WP + MySQL + WooCommerce 11.3.2 install inside the
# GitHub Actions runner, installs the CI-only mu-plugin fixture that
# registers localtest/zztestfield (+ legacy bridge) as an ARTIFICIAL
# PRECONDITION (stock WooCommerce ships no such field), starts loopback
# php -S, then runs probe.py: classic-checkout guest POSTs, Store API
# update-customer/checkout, My-Account POST, admin HTTP renders — ZZIL
# markers, counts + stored meta only. CI-generated admin/customer
# credentials are passed env-only (IL2_ADMIN_PASS / IL2_CUST_PASS) and
# never printed or written to artifacts. No production access.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export WP_DIR="${WP_DIR:-$PWD/wp-test-il2}"
export IL2_OUT="${IL2_OUT:-$PWD/tests-woo-addfields-out}"
BASE="${IL2_BASE:-http://127.0.0.1:8793}"
export IL2_BASE="$BASE"
export DB_HOST="${DB_HOST:-127.0.0.1}"
export DB_PORT="${DB_PORT:-3306}"
export DB_NAME="${DB_NAME:-wp}"
export DB_USER="${DB_USER:-wp}"
export DB_PASS="${DB_PASS:-wp-ci-dummy}"
WOO_ZIP="${IL2_WOO_ZIP:-https://downloads.wordpress.org/plugin/woocommerce.11.3.2.zip}"
WP_VERSION="${IL2_WP_VERSION:-7.2}"

gen_pass() { python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(18))' 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
export IL2_ADMIN_PASS="${IL2_ADMIN_PASS:-$(gen_pass)}"
export IL2_CUST_PASS="${IL2_CUST_PASS:-$(gen_pass)}"

mkdir -p "$IL2_OUT" "$IL2_OUT/bin"
SUMMARY="$IL2_OUT/summary.txt"
SETUP_LOG="$IL2_OUT/setup.log"
: > "$SUMMARY"; : > "$SETUP_LOG"

SERVER_PID=""
cleanup() {
  if [ -n "${SERVER_PID:-}" ]; then kill "$SERVER_PID" 2>/dev/null || true; wait "$SERVER_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT

note() { printf '%s\n' "$1" | tee -a "$SUMMARY"; }
wpcli() { wp --path="$WP_DIR" --allow-root "$@"; }
must() { local label="$1"; shift; "$@" >>"$SETUP_LOG" 2>&1 || { note "FAIL setup $label (see setup.log tail)"; tail -c 1500 "$SETUP_LOG"; exit 1; }; }

note "IL2 Woo additional-fields CI checks (throwaway runner instance only)"
note "php=$(php -v 2>/dev/null | head -1)"

# ---- PHP extensions (install only what is missing) ----
need_apt=0
for ext in mysqli curl mbstring xml zip; do
  php -m 2>/dev/null | grep -qi "^$ext$" || need_apt=1
done
if [ "$need_apt" = 1 ] && command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -qq >>"$SETUP_LOG" 2>&1 \
    && sudo apt-get install -y -qq php-mysql php-curl php-mbstring php-xml php-zip unzip >>"$SETUP_LOG" 2>&1 \
    && note "installed missing php extensions via apt" || note "WARN apt php extension install attempted"
fi

# ---- wp-cli (phar into OUT/bin, not system) ----
export PATH="$IL2_OUT/bin:$PATH"
if ! command -v wp >/dev/null 2>&1; then
  must "wp-cli download" curl -fsSL -o "$IL2_OUT/bin/wp" https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar
  chmod +x "$IL2_OUT/bin/wp"
fi
note "wp_cli=$(wp --version 2>/dev/null | head -1)"

# ---- WordPress + config ----
if [ ! -f "$WP_DIR/wp-config.php" ]; then
  must "wp core download" wp core download --path="$WP_DIR" --version="$WP_VERSION" --force
  must "wp config create" wpcli config create --dbname="$DB_NAME" --dbuser="$DB_USER" --dbpass="$DB_PASS" \
    --dbhost="$DB_HOST:$DB_PORT" --locale=en_US --extra-php='define("DISABLE_WP_CRON", true);'
fi

# ---- Wait for MySQL service ----
db_ok=0
for i in $(seq 1 30); do
  if php -r '$c=@mysqli_connect(getenv("DB_HOST"),getenv("DB_USER"),getenv("DB_PASS"),getenv("DB_NAME"),(int)getenv("DB_PORT")); exit($c?0:1);' 2>/dev/null; then db_ok=1; break; fi
  sleep 2
done
[ "$db_ok" = 1 ] || { note "FAIL mysql not reachable at $DB_HOST:$DB_PORT"; exit 1; }
note "mysql reachable"

if ! wpcli core is-installed >/dev/null 2>&1; then
  must "wp core install" wpcli core install --url="$BASE" --title="IL2 Woo AddFields" --admin_user=admin \
    --admin_password="$IL2_ADMIN_PASS" --admin_email=admin@example.com
fi
note "wp_version=$(wpcli core version 2>/dev/null)"

# ---- WooCommerce 11.3.2 (pinned to match local agent42/agent50 build) ----
if ! wpcli plugin is-installed woocommerce >/dev/null 2>&1; then
  must "woo install" wpcli plugin install "$WOO_ZIP" --activate
else
  wpcli plugin activate woocommerce >/dev/null 2>&1 || true
fi
note "woo_version=$(wpcli eval 'echo defined("WC_VERSION") ? WC_VERSION : (WC()->version ?? "");' 2>/dev/null | tail -1)"
wpcli option update woocommerce_calc_taxes no >/dev/null 2>&1 || true
wpcli option update woocommerce_currency USD >/dev/null 2>&1 || true
wpcli option update permalink_structure '' >/dev/null 2>&1 || true
wpcli rewrite structure '' >/dev/null 2>&1 || true
wpcli eval 'update_option("woocommerce_cod_settings", array_merge((array) get_option("woocommerce_cod_settings", array()), array("enabled" => "yes")));' >/dev/null 2>&1 || true

# ---- ARTIFICIAL PRECONDITION: CI-only mu-plugin fixture ----
# Registers localtest/zztestfield (Blocks API) + legacy bridge field.
# Stock WooCommerce ships no such field; fixture lives only in this
# throwaway install's mu-plugins/ and is discarded with the runner.
mkdir -p "$WP_DIR/wp-content/mu-plugins"
cp "$SCRIPT_DIR/mu-plugin-addfields.php" "$WP_DIR/wp-content/mu-plugins/il2-addfields-ci-only.php"
note "mu_plugin_fixture=installed (CI-only artificial precondition: localtest/zztestfield + legacy bridge)"

# ---- Fixture setup (product/flat-rate/COD/classic checkout page) -> facts.json ----
must "setup.php" wpcli eval-file "$SCRIPT_DIR/setup.php"
wpcli eval-file "$SCRIPT_DIR/setup.php" > "$IL2_OUT/facts-raw.txt" 2>>"$SETUP_LOG" || { note "FAIL setup.php facts"; exit 1; }
python3 - "$IL2_OUT/facts-raw.txt" "$IL2_OUT/facts.json" <<'PYEOF'
import json, sys
raw = open(sys.argv[1]).read()
dec = json.JSONDecoder()
facts = None
for i, ch in enumerate(raw):
    if ch != "{":
        continue
    try:
        obj, _end = dec.raw_decode(raw[i:])
    except Exception:
        continue
    if isinstance(obj, dict) and "product_id" in obj:
        facts = obj
        break
if facts is None:
    sys.exit("no facts JSON object with product_id in setup output (tail): " + raw[-500:])
json.dump(facts, open(sys.argv[2], "w"), indent=1)
print("facts product_id=%s woo=%s wp=%s checkout_swapped=%s" % (
    facts.get("product_id"), facts.get("woo_version"), facts.get("wp_version"),
    facts.get("checkout_swapped_to_classic")))
PYEOF
[ -s "$IL2_OUT/facts.json" ] || { note "FAIL facts.json not produced (see traceback above)"; exit 1; }
note "facts_ok product/woo/wp above; checkout page = classic shortcode, guest checkout on, COD on, flat_rate present"

# ---- Loopback server (plain permalinks; no router needed) ----
note "starting php -S $BASE"
php -S 127.0.0.1:8793 -t "$WP_DIR" >"$IL2_OUT/php-server.log" 2>&1 &
SERVER_PID=$!
code=000
for i in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE/" 2>/dev/null || echo 000)"
  [ "$code" = "200" ] && break
  sleep 1
done
note "home_status=$code"
[ "$code" = "200" ] || { note "FAIL loopback server did not answer 200"; exit 1; }

# ---- Dynamic probe (classic / Store API / My-Account / admin) ----
set +e
python3 "$SCRIPT_DIR/probe.py" 2>&1 | tee "$IL2_OUT/probe.log"
PROBE_RC=${PIPESTATUS[0]}
note "probe_rc=$PROBE_RC"
if [ "$PROBE_RC" != 0 ]; then
  note "VERDICT IL2 FAIL: probe reported FAIL checks (see results.json/summary.txt in artifact)."
else
  note "VERDICT IL2 PASS: see probe verdict line above."
fi
exit "$PROBE_RC"
