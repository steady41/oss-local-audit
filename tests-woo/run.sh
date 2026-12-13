#!/usr/bin/env bash
# GA3 WooCommerce dynamic checks — CI-ONLY script.
# Creates a throwaway WP + MySQL + WooCommerce (release zip) install inside the
# GitHub Actions runner, creates a local test order with ZZGA3 markers via
# wp-cli programmatic setters (agent18 positive control), renders the admin
# order meta box with and without a CI-only mu-plugin that un-hides shipping
# fields, classifies escaped-vs-raw marker contexts, and sanity-checks Store
# API cart totals against client-supplied bogus price fields (status/total
# only recorded). Local CI instance data only; no production access.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export WP_DIR="${WP_DIR:-$PWD/wp-test}"
export GA3_OUT="${GA3_OUT:-$PWD/tests-woo-out}"
BASE="${GA3_BASE:-http://127.0.0.1:8791}"
export DB_HOST="${DB_HOST:-127.0.0.1}"
export DB_PORT="${DB_PORT:-3306}"
export DB_NAME="${DB_NAME:-wp}"
export DB_USER="${DB_USER:-wp}"
export DB_PASS="${DB_PASS:-wp-ci-dummy}"
ADMIN_PASS="${GA3_ADMIN_PASS:-ci-admin-pass-ga3}"
WOO_ZIP="${GA3_WOO_ZIP:-https://downloads.wordpress.org/plugin/woocommerce.latest-stable.zip}"
WP_VERSION="${GA3_WP_VERSION:-latest}"

mkdir -p "$GA3_OUT" "$GA3_OUT/bin"
SUMMARY="$GA3_OUT/summary.txt"
SNIPPETS="$GA3_OUT/snippets.txt"
STOREAPI="$GA3_OUT/storeapi.txt"
: > "$SUMMARY"; : > "$SNIPPETS"; : > "$STOREAPI"; : > "$GA3_OUT/render.log"

SERVER_PID=""
cleanup() {
  if [ -n "${SERVER_PID:-}" ]; then kill "$SERVER_PID" 2>/dev/null || true; wait "$SERVER_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT

note() { printf '%s\n' "$1" | tee -a "$SUMMARY"; }
FAIL=0
check_eq() { # $1 label $2 got $3 want
  if [ "$2" = "$3" ]; then note "PASS $1 got=$2 want=$3";
  else note "FAIL $1 got=$2 want=$3"; FAIL=1; fi
}
has() { if grep -qF -- "$2" "$1" 2>/dev/null; then echo yes; else echo no; fi; }
wpcli() { wp --path="$WP_DIR" --allow-root "$@"; }

extract_snippets() { # $1 htmlfile $2 label
  {
    echo "== $2 =="
    grep -o -E '.{0,40}ZZGA3.{0,110}' "$1" 2>/dev/null | head -n 30 | head -c 3000 || true
    echo
  } >> "$SNIPPETS"
}

note "GA3 WooCommerce local CI checks (throwaway runner instance only)"
note "php=$(php -v 2>/dev/null | head -1)"

# ---- PHP extensions (install only what is missing) ----
need_apt=0
for ext in mysqli curl mbstring xml zip; do
  php -m 2>/dev/null | grep -qi "^$ext$" || need_apt=1
done
if [ "$need_apt" = 1 ] && command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -qq && sudo apt-get install -y -qq php-mysql php-curl php-mbstring php-xml php-zip unzip >/dev/null 2>&1 \
    && note "installed missing php extensions via apt" || note "WARN apt php extension install attempted"
fi

# ---- wp-cli (phar into OUT/bin, not system) ----
export PATH="$GA3_OUT/bin:$PATH"
if ! command -v wp >/dev/null 2>&1; then
  curl -fsSL -o "$GA3_OUT/bin/wp" https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar \
    && chmod +x "$GA3_OUT/bin/wp"
fi
note "wp_cli=$(wp --version 2>/dev/null | head -1)"

# ---- WordPress + config ----
if [ ! -f "$WP_DIR/wp-config.php" ]; then
  wp core download --path="$WP_DIR" --version="$WP_VERSION" --force >/dev/null
  wpcli config create --dbname="$DB_NAME" --dbuser="$DB_USER" --dbpass="$DB_PASS" \
    --dbhost="$DB_HOST:$DB_PORT" --locale=en_US \
    --extra-php='define("DISABLE_WP_CRON", true);' >/dev/null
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
  wpcli core install --url="$BASE" --title="GA3 Woo Local" --admin_user=admin \
    --admin_password="$ADMIN_PASS" --admin_email=admin@example.com >/dev/null
fi
note "wp_version=$(wpcli core version 2>/dev/null)"

# ---- WooCommerce release install ----
if ! wpcli plugin is-installed woocommerce >/dev/null 2>&1; then
  wpcli plugin install "$WOO_ZIP" --activate >/dev/null
else
  wpcli plugin activate woocommerce >/dev/null 2>&1 || true
fi
note "woo_version=$(wpcli eval 'echo defined("WC_VERSION") ? WC_VERSION : (WC()->version ?? "");' 2>/dev/null | tail -1)"
wpcli option update woocommerce_calc_taxes no >/dev/null 2>&1 || true
wpcli option update woocommerce_currency USD >/dev/null 2>&1 || true
wpcli option update permalink_structure '' >/dev/null 2>&1 || true
wpcli rewrite structure '' >/dev/null 2>&1 || true
wpcli eval 'update_option("woocommerce_cod_settings", array_merge((array) get_option("woocommerce_cod_settings", array()), array("enabled" => "yes")));' >/dev/null 2>&1 || true

# Input-side sanitizer evidence (agent18: sanitize_text_field strips tags).
SAN_OUT="$(wpcli eval 'echo sanitize_text_field("ZZGA3<b>MARK</b>");' 2>/dev/null | tail -1)"
note "sanitize_text_field_ZZGA3bMARK=$SAN_OUT"
check_eq "sanitize_text_field strips tags" "$SAN_OUT" "ZZGA3MARK"

# ---- Create product + order with markers (programmatic setters, positive control) ----
CREATE_OUT="$GA3_OUT/create-out.txt"
wpcli eval-file "$SCRIPT_DIR/create-order.php" > "$CREATE_OUT" 2>&1 || { note "FAIL create-order.php"; cat "$CREATE_OUT" | head -c 1500; exit 1; }
PRODUCT_ID="$(sed -n 's/^PRODUCT_ID=//p' "$CREATE_OUT" | tail -1)"
ORDER_ID="$(sed -n 's/^ORDER_ID=//p' "$CREATE_OUT" | tail -1)"
STORED_COMPANY="$(sed -n 's/^STORED_SHIPPING_COMPANY=//p' "$CREATE_OUT" | tail -1)"
note "product_id=$PRODUCT_ID order_id=$ORDER_ID"
note "stored_shipping_company=$STORED_COMPANY"
[ -n "$ORDER_ID" ] || { note "FAIL no order created"; exit 1; }
case "$STORED_COMPANY" in
  *'ZZGA3<b>MARK</b>'*) note "stored_raw_company=yes (setter bypasses checkout sanitizer, as agent18 predicted)" ;;
  *) note "stored_raw_company=no"; check_eq "stored company retains raw marker" "no" "yes" ;;
esac

# ---- Render admin meta box: baseline (stock field list) ----
render_order() { # $1 outfile
  GA3_ORDER_ID="$ORDER_ID" GA3_RENDER_OUT="$1" wpcli eval-file "$SCRIPT_DIR/render-order.php" >>"$GA3_OUT/render.log" 2>&1
}
render_order "$GA3_OUT/render-baseline.html" || note "WARN baseline render exit nonzero"
extract_snippets "$GA3_OUT/render-baseline.html" "baseline stock fields, no mu-plugin"

# ---- Render again with CI-only un-hide mu-plugin fixture ----
mkdir -p "$WP_DIR/wp-content/mu-plugins"
cp "$SCRIPT_DIR/mu-plugin-unhide-shipping.php" "$WP_DIR/wp-content/mu-plugins/ga3-unhide-shipping-ci-only.php"
render_order "$GA3_OUT/render-unhidden.html" || note "WARN unhidden render exit nonzero"
extract_snippets "$GA3_OUT/render-unhidden.html" "with CI mu-plugin un-hiding shipping fields"

BASE_ESC="$(has "$GA3_OUT/render-baseline.html" 'ZZGA3&lt;b&gt;MARK')"
BASE_RAW="$(has "$GA3_OUT/render-baseline.html" 'ZZGA3<b>MARK</b>')"
UNHID_RAWB="$(has "$GA3_OUT/render-unhidden.html" 'ZZGA3<b>MARK</b>')"
UNHID_RAWA="$(has "$GA3_OUT/render-unhidden.html" '<a href="https://example.com/ga3">ZZGA3LINK</a>')"
UNHID_IMG="$(has "$GA3_OUT/render-unhidden.html" '<img src="https://127.0.0.1:9/xZZGA3"')"
UNHID_SCRIPT="$(has "$GA3_OUT/render-unhidden.html" '<script>window.ZZGA3S')"
UNHID_ONERROR="$(has "$GA3_OUT/render-unhidden.html" 'onerror="window.ZZGA3')"
UNHID_BILLRAW="$(has "$GA3_OUT/render-unhidden.html" 'ZZGA3<b>BILLMARK</b>')"
UNHID_PHONERAW="$(has "$GA3_OUT/render-unhidden.html" 'ZZGA3<b>PHONE</b>')"

note "baseline: company_escaped=$BASE_ESC company_raw=$BASE_RAW"
note "unhidden: raw_b=$UNHID_RAWB raw_a=$UNHID_RAWA img_tag=$UNHID_IMG script_tag=$UNHID_SCRIPT onerror_attr=$UNHID_ONERROR billing_raw=$UNHID_BILLRAW phone_raw=$UNHID_PHONERAW"

check_eq "baseline formatted address escapes company (agent18 §1a)" "$BASE_ESC" "yes"
check_eq "baseline no raw company in detail loop (show=false)" "$BASE_RAW" "no"
check_eq "unhidden detail loop renders kses-allowed <b> (residual, plugin+raw writer only)" "$UNHID_RAWB" "yes"
check_eq "unhidden detail loop renders kses-allowed <a>" "$UNHID_RAWA" "yes"
check_eq "unhidden no live <script> (wp_kses_post strips)" "$UNHID_SCRIPT" "no"
check_eq "unhidden no onerror attribute (wp_kses_post strips)" "$UNHID_ONERROR" "no"
check_eq "billing company never raw (esc_html branch parity check)" "$UNHID_BILLRAW" "no"
check_eq "shipping phone never raw (wc_make_phone_clickable)" "$UNHID_PHONERAW" "no"

# ---- Store API sanity (guest, loopback php -S) ----
note "store_api: starting php -S $BASE"
php -S 127.0.0.1:8791 -t "$WP_DIR" >"$GA3_OUT/php-server.log" 2>&1 &
SERVER_PID=$!
for i in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE/" 2>/dev/null || echo 000)"
  [ "$code" = "200" ] && break
  sleep 1
done
note "store_api home_status=$code"

COOKIES="$GA3_OUT/cookies.txt"; : > "$COOKIES"
NONCE=""; CART_TOKEN=""; HTTP_STATUS=""
do_req() { # $1 method $2 route $3 json $4 bodyfile
  local method="$1" route="$2" json="${3:-}" bodyf="$4"
  local -a args=(-s -o "$bodyf" -w '%{http_code}' -D "$GA3_OUT/headers.txt" -b "$COOKIES" -c "$COOKIES" -X "$method")
  [ -n "$NONCE" ] && args+=(-H "Nonce: $NONCE")
  [ -n "$CART_TOKEN" ] && args+=(-H "Cart-Token: $CART_TOKEN")
  [ -n "$json" ] && args+=(-H "Content-Type: application/json" --data "$json")
  HTTP_STATUS="$(curl "${args[@]}" "$BASE/?rest_route=$route" 2>/dev/null || echo 000)"
  local n t
  n="$(grep -i '^x-wc-store-api-nonce:' "$GA3_OUT/headers.txt" 2>/dev/null | tail -1 | cut -d: -f2- | tr -d ' \r' || true)"
  t="$(grep -i '^cart-token:' "$GA3_OUT/headers.txt" 2>/dev/null | tail -1 | cut -d: -f2- | tr -d ' \r' || true)"
  [ -n "$n" ] && NONCE="$n"
  [ -n "$t" ] && CART_TOKEN="$t"
}
total_of() { # $1 bodyfile -> totals.total_price (newer Woo), fallback totals.total; only this field is read
  python3 -c 'import json,sys
try:
 d=json.load(open(sys.argv[1])); t=d.get("totals",{})
 print((t.get("total_price") or t.get("total") or "") if isinstance(t,dict) else "")
except Exception: print("")' "$1" 2>/dev/null || echo ""
}
record_store() { printf '%s status=%s total=%s\n' "$1" "$HTTP_STATUS" "$(total_of "$2")" >> "$STOREAPI"; }

do_req GET "/wc/store/v1/cart" "" "$GA3_OUT/cart0.json"; record_store "cart_get_initial" "$GA3_OUT/cart0.json"
do_req POST "/wc/store/v1/cart/add-item" "{\"id\":$PRODUCT_ID,\"quantity\":1}" "$GA3_OUT/cart1.json"
record_store "cart_add_clean" "$GA3_OUT/cart1.json"
CLEAN_TOTAL="$(total_of "$GA3_OUT/cart1.json")"; CLEAN_STATUS="$HTTP_STATUS"
check_eq "storeapi clean add-item status 2xx" "$(case "$CLEAN_STATUS" in 2*) echo ok;; *) echo "$CLEAN_STATUS";; esac)" "ok"
check_eq "storeapi clean total is server price 1000 (\\\$10, taxes off)" "$CLEAN_TOTAL" "1000"

# Tamper attempt: bogus client price/total fields alongside a second unit.
do_req POST "/wc/store/v1/cart/add-item" "{\"id\":$PRODUCT_ID,\"quantity\":1,\"price\":1,\"regular_price\":1,\"sale_price\":1,\"prices\":{\"price\":1,\"regular_price\":1},\"total\":1,\"totals\":{\"total\":1,\"subtotal\":1}}" "$GA3_OUT/cart2.json"
record_store "cart_add_bogus_price_fields" "$GA3_OUT/cart2.json"
TAMPER_STATUS="$HTTP_STATUS"; TAMPER_TOTAL="$(total_of "$GA3_OUT/cart2.json")"
if [ "${TAMPER_STATUS#2}" != "$TAMPER_STATUS" ]; then
  # Accepted: server must charge full price for unit 2 -> 2000, never 1/2/1001.
  check_eq "storeapi bogus-price add ignored, total=2000" "$TAMPER_TOTAL" "2000"
  EXPECTED_AFTER="2000"
else
  do_req GET "/wc/store/v1/cart" "" "$GA3_OUT/cart3.json"; record_store "cart_get_after_tamper_rejected" "$GA3_OUT/cart3.json"
  check_eq "storeapi bogus-price add rejected, total unchanged 1000" "$(total_of "$GA3_OUT/cart3.json")" "1000"
  EXPECTED_AFTER="1000"
fi

# Optional checkout tamper attempt: record status/total only; assert only if 2xx.
CO_ADDR='"first_name":"GA3","last_name":"Tester","address_1":"1 Main St","city":"Springfield","state":"CA","postcode":"12345","country":"US"'
do_req POST "/wc/store/v1/checkout" "{\"billing_address\":$CO_ADDR,\"shipping_address\":$CO_ADDR,\"payment_method\":\"cod\",\"payment_data\":[],\"price\":1,\"total\":1,\"totals\":{\"total\":1}}" "$GA3_OUT/checkout.json"
record_store "checkout_post_bogus_totals" "$GA3_OUT/checkout.json"
if [ "${HTTP_STATUS#2}" != "$HTTP_STATUS" ]; then
  check_eq "storeapi checkout 2xx total stays server-computed ($EXPECTED_AFTER)" "$(total_of "$GA3_OUT/checkout.json")" "$EXPECTED_AFTER"
else
  note "storeapi checkout_tamper rejected/incomplete status=$HTTP_STATUS (recorded, not asserted)"
fi
cat "$STOREAPI" | tee -a "$SUMMARY"

# ---- Verdict ----
if [ "$FAIL" = 0 ]; then
  note "VERDICT GA3 PASS: core shipping fields escaped/hidden by default; raw HTML only via CI mu-plugin un-hide + non-sanitizing writer, and wp_kses_post strips script/onerror; Store API totals server-side."
else
  note "VERDICT GA3 FAIL: see FAIL lines above (unexpected regression or CI breakage)."
fi
exit "$FAIL"
