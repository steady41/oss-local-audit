#!/usr/bin/env bash
# GA5 orchestrator. Assumes WP_PATH (installed) + MySQL service already up (workflow step).
# Starts loopback PHP server, runs setup -> subscribe -> verify -> render -> export
# -> admin capture -> snippet verdict -> redacted artifact. Logs capped on stdout.
set -u
cd "$(dirname "$0")/.."   # repo root
export RESULTS_DIR="${RESULTS_DIR:-results}"
WP_URL="${WP_URL:-http://127.0.0.1:8911}"
mkdir -p "$RESULTS_DIR"

{
  echo "php: $(php -v 2>&1 | head -1)"
  wp --version 2>&1 | head -1
  wp core version --path="${WP_PATH:?}" 2>&1 | head -1
  wp plugin get woocommerce --field=version --path="${WP_PATH}" 2>&1 | sed 's/^/woocommerce=/'
  wp plugin get mailpoet --field=version --path="${WP_PATH}" 2>&1 | sed 's/^/mailpoet=/'
} > "$RESULTS_DIR/versions.txt" 2>&1
head -c 1500 "$RESULTS_DIR/versions.txt"; echo

# CI-only mu-plugin: waive behavioral-signal + throttling checks for the 4 rapid
# loopback subscribes (upstream integration tests do the same via filter). NOT plugin code.
mkdir -p "${WP_PATH}/wp-content/mu-plugins"
cat > "${WP_PATH}/wp-content/mu-plugins/ga5-harness.php" <<'PHP'
<?php
// GA5 CI harness only (ephemeral loopback instance): see tests-mailpoet/run.sh
add_filter('mailpoet_behavioral_signals_looks_human', '__return_true');
add_filter('mailpoet_subscription_limit_enabled', '__return_false');
PHP

php -S 127.0.0.1:8911 -t "${WP_PATH}" > "$RESULTS_DIR/php-server.log" 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null || true' EXIT
for i in $(seq 1 30); do
  curl -s -o /dev/null --max-time 5 "$WP_URL/" && break || sleep 1
done
echo "server up: $(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$WP_URL/")"

step() { echo "=== $1 ==="; }
step setup
wp eval-file tests-mailpoet/setup.php --path="${WP_PATH}" 2>&1 | head -c 2000; echo
step subscribe
WP_URL="$WP_URL" RESULTS_DIR="$RESULTS_DIR" python3 tests-mailpoet/subscribe.py 2>&1 | head -c 3000; echo
step verify-db
wp eval-file tests-mailpoet/verify.php --path="${WP_PATH}" 2>&1 | head -c 2500; echo
step render
wp eval-file tests-mailpoet/render.php --path="${WP_PATH}" 2>&1 | head -c 6000; echo
step export
wp eval-file tests-mailpoet/export.php --path="${WP_PATH}" 2>&1 | head -c 2500; echo
step capture-admin
bash tests-mailpoet/capture-admin.sh 2>&1 | head -c 2500; echo
step verdict
python3 tests-mailpoet/snippet.py "$RESULTS_DIR" "$RESULTS_DIR/verdict.txt" | head -c 6000; echo
step redact
python3 tests-mailpoet/redact.py "$RESULTS_DIR" artifact 2>&1 | head -c 2000; echo
kill $SRV 2>/dev/null || true
trap - EXIT
echo "GA5_RUN_DONE (server stopped)"
ls -la artifact 2>/dev/null | head -c 1500
