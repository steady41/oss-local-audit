# Agent141 — MOODLE-B-VERIFY (Assign save_grade separate-groups)

Mode: LOCAL OSS AUDIT via GitHub Actions CI only (branch agent136-moodle only). No prod requests/accounts/submissions, factoress untouched, ephemeral CI creds only (masked/not in repo).

Target: moodle/moodle@f9d73c4aefc3c3b0b47f422a9148673476a76976 (6.0dev)
Repo/branch: steady41/oss-local-audit @ agent136-moodle (existing agent136 harness reused)

## Hypothesis B (agent110 §B)
Assign `save_grade(s)` (locallib.php:10350) checks only `mod/assign:grade` at module context, no separate-groups check on target userid (vs `can_view_grades`/`can_edit_submission`). Marking-allocation check in `apply_grade_to_user` mitigates only when allocation enabled. Test with allocation OFF: teacher T with access to group G1 only grades student S2 in group G2 (different group, separate groups mode) via WS `mod_assign_save_grade`, grade 66.6 distinctive. Controls: `can_view_grades(S2)` for T (expect false), legit grade for S1 in G1 (expect success).

## Verdict
TBD

## CI plan
Reuse agent136 pgsql phpunit workflow on branch agent136-moodle, add ONE test file adapted from existing assign grading tests (`mod/assign/tests/*grade*` patterns in sparse checkout `~/bugbounty/oss-local/01-recon-81/moodle/public/mod/assign/`). Print booleans only. Max 2 fix iterations.

## Evidence
TBD: `~/bugbounty/oss-local/03-evidence/agent141-moodle-b/` (run-info + scrubbed logs + test)

## Blockers
TBD
