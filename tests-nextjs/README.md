# Next.js fixtures (GH7-NEXTJS-CI)

Minimal loopback-only fixture apps reproducing two local findings in GitHub Actions.
Pinned: `next@16.5.1`, `react/react-dom@19.1.1` (same as agent4/agent15 local fixtures).

- `/` — USECACHE (agent4): `'use cache: private'` function reads
  `x-forwarded-host` / `x-tenant-custom` / `user-agent` via `headers()` and returns
  them plus `Date.now()`. Probe sequence A1,A2,A3,B1,C1,A4 (x-forwarded-host tenant
  switch is the denylisted-only difference; B1/C1 are keyed-header controls).
  Probe output records marker booleans / timestamp-match Y/N only.
- `/csrf` — NEXT-CSRF (agent15): Server Action form; action reads cookie
  `csrf-probe`, redirects to `/done`. Probe is a multipart form POST with the
  rendered `$ACTION_ID_...` field plus crafted `Origin` / `x-forwarded-host` pairs
  (T1 legit, T2 spoof, T3 evil, T4 no-XFH, T6 uppercase-XFH, T7 comma-XFH, T5 invalid-Origin).
  Probe output records HTTP status codes only.

Workflow: `.github/workflows/nextjs-fixtures.yml` (workflow_dispatch, Node 24).
Servers bind `127.0.0.1` only and are killed after each probe. No secrets.
