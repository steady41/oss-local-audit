# Agent257 PLAYGROUND-P2-VERIFY — skeleton

- Status: STEP0 started 2026-12-15
- Blocked: no (pending clone/push below)
- Candidate (only P2): CORS-proxy deployment rate limiter fails open on malformed/spoofed XFF.
  - Agent236 §P2: `php-cors-proxy-deployment/cors-proxy-config.php:181-187` (identical copy in `website-deployment/`) takes `HTTP_X_FORWARDED_FOR` as bucket key; if it fails `FILTER_VALIDATE_IP`, `playground_cors_proxy_maybe_rate_limit()` returns `false` with no exit. Caller `cors-proxy.php:55-56` ignores the return value.
  - Condition (Agent236): only exploitable if edge does not overwrite XFF with a single IP (code comment :179-180 trusts WP Cloud). Rotating valid IPs would work too if XFF passes through at all.
- Clone to use: agent247 used `oss-local/01-recon-236/playground` (HEAD ab6b099fde91e81bf84c7f667f9aec7260ae6a71); re-verify in CI at pinned ref.
- Plan: clone `steady41/oss-local-audit` to `/tmp/opencode/oss-agent257`, checkout EXISTING branch `agent247-playground` (fetch+rebase), push skeleton commit; CI (max 2 iterations) reusing agent247 workflow/php harness style on that branch: standalone php script calling the deployment rate-limit function/config code from checkout (trace exact function from Agent236 refs):
  - (1) valid single XFF ip -> counted/limited after threshold (fixture counter store in tmp file, semantics as code)
  - (2) malformed XFF "not-an-ip" -> fail-open true (no limit enforced / exception swallowed)
  - (3) spoofed XFF rotating ips each request -> never reaches limit (fail-open/bypass booleans)
  - (4) missing XFF -> fallback key behavior
  - Print booleans only, no external fetch (localhost fixture only). If function is deployment-config glue not unit-callable in repo tree, state boundary and do static trace + harness replicating its exact branch logic from source lines (label replication).
- Evidence: `~/bugbounty/wordpress/03-evidence/agent257-playground-p2/`
- Caveat: Deployment-edge caveat explicit (edge may overwrite XFF). No prod playground requests.
- php locally: absent (like agent247) — harness runs in CI.

## CI
- (pending)

## Booleans (per case)
- (pending)

## Verdict
- (pending — must finish non-empty: confirmed-local-harness / refuted / blocked + booleans per case)

## Log
- STEP0 skeleton created.
- Read capped: Agent236 §P2 (lines 54-64) in `~/bugbounty/oss-local/02-notes/agent236-playground.md`; Agent247 note harness pattern in `~/bugbounty/wordpress/02-notes/agent247-playground-verify.md`.
- Code read locally: `cors-proxy-config.php:172-199` (maybe_rate_limit: XFF ?? REMOTE_ADDR :181, FILTER_VALIDATE_IP fail -> error_log + return false :183-187, else TokenBucket obtain_token -> 429+exit :189-198); `cors-proxy.php:55-56` bare call, return ignored; identical copies php-cors-proxy-deployment/ vs website-deployment/ (diff empty locally). Token bucket needs MySQL DB_* constants + mysqli (deployment glue) — valid-IP counting path therefore needs labelled replication with fixture counter; invalid branch is directly callable (returns before DB). Agent236 probe: `probe-ratelimit-failopen.php`.
- Boundary note (preliminary): real function IS callable for invalid/missing-XFF branches (no DB touched); valid-IP threshold semantics live in SQL `obtain_token` (:67-168) requiring MySQL — replicate those semantics in tmp-file fixture, label replication, and also probe real function in subprocess for valid IP (DB-unavailable behaviour: obtain_token false -> 429 exit).
