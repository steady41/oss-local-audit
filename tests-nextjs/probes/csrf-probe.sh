#!/usr/bin/env bash
# NEXT-CSRF probe (agent15 matrix). Loopback only.
# Output records HTTP status codes only.
set -u
BASE="${1:?usage: csrf-probe.sh <base-url> <out-file>}"
OUT="${2:?usage: csrf-probe.sh <base-url> <out-file>}"
: > "$OUT"

TMPHTML="$(mktemp)"
curl -s "$BASE/csrf" -o "$TMPHTML"
ACTION_ID="$(grep -o '\$ACTION_ID_[A-Za-z0-9]*' "$TMPHTML" | head -1)"
rm -f "$TMPHTML"
if [ -n "$ACTION_ID" ]; then echo "ACTION_ID_found=Y" >> "$OUT"; else echo "ACTION_ID_found=N" >> "$OUT"; fi

# probe LABEL PROBE_COOKIE ORIGIN [XFH]
probe() {
  local label="$1" cookie="$2" origin="$3" xfh="${4:-}"
  local code
  if [ -n "$xfh" ]; then
    code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -F "${ACTION_ID}=" \
      -H "Origin: $origin" -H "x-forwarded-host: $xfh" -H "Cookie: csrf-probe=$cookie" "$BASE/csrf")
  else
    code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -F "${ACTION_ID}=" \
      -H "Origin: $origin" -H "Cookie: csrf-probe=$cookie" "$BASE/csrf")
  fi
  echo "${label}_status=${code}" >> "$OUT"
}

probe T1 T1legit "$BASE"
probe T2 T2spoof 'https://victim.example' 'victim.example'
probe T3 T3evil 'https://evil.example' 'victim.example'
probe T4 T4noxfg 'https://victim.example'
probe T6 T6upper 'https://victim.example' 'VICTIM.EXAMPLE'
probe T7 T7comma 'https://victim.example' 'victim.example, evil.com'
probe T5 T5bad 'not-a-url' 'victim.example'

health=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/csrf")
echo "health_status=${health}" >> "$OUT"
cat "$OUT"
