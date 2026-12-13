#!/usr/bin/env bash
# USECACHE collision probe (agent4 sequence). Loopback only.
# Output records marker booleans / timestamp-match Y/N only (no raw marker values).
set -u
BASE="${1:?usage: usecache-probe.sh <base-url> <out-file>}"
OUT="${2:?usage: usecache-probe.sh <base-url> <out-file>}"

fetch_marker() {
  curl -s "$@" "$BASE/" | grep -o 'XFH=[^ ]* CUSTOM=[^ ]* UA=[^ ]* T=[0-9]*' | head -1
}
field() { # $1=marker $2=name(XFH|CUSTOM|UA|T)
  printf '%s' "$1" | sed -n "s/.*$2=\\([^ ]*\\).*/\\1/p" | head -1
}
yn() { if [ -n "${1:-}" ] && [ "$1" = "${2:-}" ]; then printf 'Y'; else printf 'N'; fi; }

A1=$(fetch_marker -H 'x-forwarded-host: tenant-a.zzmarker' -H 'x-tenant-custom: AZZ' -H 'user-agent: ua-a')
A2=$(fetch_marker -H 'x-forwarded-host: tenant-b.zzmarker' -H 'x-tenant-custom: AZZ' -H 'user-agent: ua-a')
sleep 2
A3=$(fetch_marker -H 'x-forwarded-host: tenant-b.zzmarker' -H 'x-tenant-custom: AZZ' -H 'user-agent: ua-a')
B1=$(fetch_marker -H 'x-forwarded-host: tenant-b.zzmarker' -H 'x-tenant-custom: BZZ' -H 'user-agent: ua-a')
C1=$(fetch_marker -H 'x-forwarded-host: tenant-b.zzmarker' -H 'x-tenant-custom: AZZ' -H 'user-agent: ua-b')
sleep 1
A4=$(fetch_marker -H 'x-forwarded-host: tenant-b.zzmarker' -H 'x-tenant-custom: AZZ' -H 'user-agent: ua-a')

{
  echo "A1_seen=$(yn "$A1" "$A1")"
  echo "A1_xfh_is_A=$(yn "$(field "$A1" XFH)" 'tenant-a.zzmarker')"
  echo "A1_custom_is_AZZ=$(yn "$(field "$A1" CUSTOM)" 'AZZ')"
  echo "A1_ua_is_uaa=$(yn "$(field "$A1" UA)" 'ua-a')"
  echo "A2_xfh_matches_A1=$(yn "$(field "$A2" XFH)" "$(field "$A1" XFH)")"
  echo "A2_t_matches_A1=$(yn "$(field "$A2" T)" "$(field "$A1" T)")"
  echo "A2_custom_matches_A1=$(yn "$(field "$A2" CUSTOM)" "$(field "$A1" CUSTOM)")"
  echo "A2_ua_matches_A1=$(yn "$(field "$A2" UA)" "$(field "$A1" UA)")"
  if [ "$(yn "$(field "$A2" XFH)" "$(field "$A1" XFH)")" = Y ] && [ "$(yn "$(field "$A2" T)" "$(field "$A1" T)")" = Y ]; then echo "A2_collision=Y"; else echo "A2_collision=N"; fi
  echo "A3_xfh_is_B=$(yn "$(field "$A3" XFH)" 'tenant-b.zzmarker')"
  echo "A3_t_matches_A1=$(yn "$(field "$A3" T)" "$(field "$A1" T)")"
  echo "B1_xfh_is_B=$(yn "$(field "$B1" XFH)" 'tenant-b.zzmarker')"
  echo "B1_custom_is_BZZ=$(yn "$(field "$B1" CUSTOM)" 'BZZ')"
  echo "B1_t_matches_A1=$(yn "$(field "$B1" T)" "$(field "$A1" T)")"
  echo "C1_xfh_is_B=$(yn "$(field "$C1" XFH)" 'tenant-b.zzmarker')"
  echo "C1_ua_is_uab=$(yn "$(field "$C1" UA)" 'ua-b')"
  echo "C1_t_matches_A1=$(yn "$(field "$C1" T)" "$(field "$A1" T)")"
  echo "A4_xfh_is_B=$(yn "$(field "$A4" XFH)" 'tenant-b.zzmarker')"
  echo "A4_xfh_matches_A1=$(yn "$(field "$A4" XFH)" "$(field "$A1" XFH)")"
  echo "A4_t_matches_A1=$(yn "$(field "$A4" T)" "$(field "$A1" T)")"
} > "$OUT"
cat "$OUT"
