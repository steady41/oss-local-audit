# Agent150 DOLIBARR-RETRY (skeleton)

- Target: Dolibarr/dolibarr@23ec08aa433a785cffa37f958fe60632c089303c (via agent134 harness)
- Hypothesis (from agent134): Payments API `_checkAccessToPaymentForExternalUser` returns true for all internal users; internal attacker with `facture:lire/creer/paiement`, no `societe:client:voir`, not salesrep of victim can GET/list/PUT/DELETE victim payments by id, while invoices endpoint correctly 403s (control).
- Verdict: TBD (running; blocked if stuck — never finish silent)
- Mode: local OSS audit, CI only on branch `agent134-dolibarr`, no prod/submissions, no secrets in logs.

## STEP0
- Existing branch `agent134-dolibarr` (bee33e3) reused; harness bootstrap+migrations+Apache green in agent134 run3 (49103634141).
- Agent134 blocker: test setUp login 403, `API_ENABLE_LOGIN_API` disabled (api_login.class.php:44 `getDolGlobalInt`, reads `llx_const` via `$conf->global`). Upstream `AllTests.php:107` sets it to `'1'` via `dolibarr_set_const` (default type `chaine`, entity 1); single-file runs skip it.
- Agent150 fix: after module enables in workflow, mysql DELETE+INSERT `llx_const` (`API_ENABLE_LOGIN_API`, entity 1, value `1`, type `integer`, visible 0), then SELECT verify. Then run agent134 test unchanged; record RESULTS134 statuses (PAIEMENT_GET, LIST, PUT, DELETE, INVOICE_GET control). Max 2 new iterations.

## Evidence
~/bugbounty/oss-local/03-evidence/agent150-dolibarr/ (note: ~/bugbounty/oss-local/02-notes/agent150-dolibarr-retry.md)
