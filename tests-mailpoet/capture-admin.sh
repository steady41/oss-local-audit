#!/usr/bin/env bash
# GA5 admin capture (authenticated curl, loopback only):
#  1) wp-login -> admin subscribers page HTML (extract mailpoet_token + wp_rest nonce)
#  2) REST listing  GET ?rest_route=/mailpoet/v1/subscribers
#  3) AJAX detail   POST action=mailpoet endpoint=subscribers method=get (per marker sub)
# Raw responses land in results/ (internal); redaction happens before upload.
set -u
WP_URL="${WP_URL:-http://127.0.0.1:8911}"
R="${RESULTS_DIR:-results}"
mkdir -p "$R"
JAR="$R/cookies.txt"; rm -f "$JAR"

# prime wordpress_test_cookie first (WP login refuses logins without it)
curl -s -c "$JAR" -b "$JAR" --max-time 30 -o /dev/null "$WP_URL/wp-login.php"
LOGIN_CODE=$(curl -s -c "$JAR" -b "$JAR" --max-time 30 -w '%{http_code}' \
  --data-urlencode "log=${WP_ADMIN_USER:-ga5admin}" \
  --data-urlencode "pwd=${WP_ADMIN_PW:-}" \
  --data-urlencode "wp-submit=Log In" \
  --data-urlencode "testcookie=1" \
  --data-urlencode "redirect_to=${WP_URL}/wp-admin/admin.php?page=mailpoet-subscribers" \
  -o "$R/login-response.html" "$WP_URL/wp-login.php")
echo "login_http=$LOGIN_CODE cookies=$(grep -c wordpress_logged_in "$JAR" || true) login_resp_bytes=$(wc -c < "$R/login-response.html")"

curl -s -b "$JAR" --max-time 30 -D "$R/admin-headers.txt" -o /dev/null \
  "$WP_URL/wp-admin/admin.php?page=mailpoet-subscribers"
grep -i '^location:' "$R/admin-headers.txt" | sed 's/^/admin_redirect=/' | head -c 500; echo
# follow whatever interstitial redirect WP/Woo issues, then keep the final page
PAGE_CODE=$(curl -s -L -b "$JAR" --max-time 30 -w '%{http_code} %{url_effective}' -o "$R/admin-page.html" \
  "$WP_URL/wp-admin/admin.php?page=mailpoet-subscribers")
echo "admin_page_http=$PAGE_CODE"

TOKEN=$(python3 -c "
import re
h=open('$R/admin-page.html',errors='ignore').read()
m=re.search(r'mailpoet_token\s*=\s*\"([^\"]+)\"',h)
print(m.group(1) if m else '')
")
REST_NONCE=$(python3 -c "
import re
h=open('$R/admin-page.html',errors='ignore').read()
m=re.search(r'mailpoet_subscribers_api.*?\"nonce\"\s*:\s*\"([^\"]+)\"',h,re.S)
print(m.group(1) if m else '')
")
echo "admin token_len=${#TOKEN} rest_nonce_len=${#REST_NONCE} page_bytes=$(wc -c < "$R/admin-page.html")"

curl -s -b "$JAR" --max-time 30 -H "X-WP-Nonce: $REST_NONCE" \
  -o "$R/admin-listing.json" \
  "$WP_URL/?rest_route=/mailpoet/v1/subscribers&per_page=100"

python3 - "$R" "$WP_URL" "$JAR" "$TOKEN" <<'PY'
import json, os, subprocess, sys
root, wp, jar, token = sys.argv[1:5]
ids = json.load(open(os.path.join(root, "ids.json"))) if os.path.exists(os.path.join(root, "ids.json")) else {}
for email, sid in ids.items():
    out = os.path.join(root, f"admin-detail-{sid}.json")
    subprocess.run(["curl", "-s", "-b", jar, "--max-time", "30", "-o", out,
                    "--data-urlencode", "action=mailpoet",
                    "--data-urlencode", "api_version=v1",
                    "--data-urlencode", "endpoint=subscribers",
                    "--data-urlencode", "method=get",
                    "--data-urlencode", f"token={token}",
                    "--data-urlencode", f"data[id]={sid}",
                    f"{wp}/wp-admin/admin-ajax.php"], check=False)
    print(f"detail id={sid} bytes={os.path.getsize(out) if os.path.exists(out) else 0}")
PY
echo "capture-admin done"
