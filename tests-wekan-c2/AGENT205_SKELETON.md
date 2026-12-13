# Agent205 WEKAN-C2-VERIFY — RESULT

- Verdict: **CONFIRMED (method-level boundary)** — read-only board member harvests a non-member instance user's email via `searchUsers`, bypassing the invite-role gate. Not a full Meteor+Mongo+DDP run (see Boundary).
- Claim (agent187 §C2): `searchUsers(query, boardId)` server/models/users.js:3555-3633 requires only logged-in + active membership of named board (any role incl read-only viewer); regex-searches username/profile.fullname/emails.address instance-wide, returns sanitizeUserForSearch incl emails.address slice 5, rate-limited 20/10s; bypasses invite-role gate roleMayInvite default ['board-admin','normal'] (models/inviteToBoardRolesSettings.js:25-26); bounded by org/team restriction only if enabled (:3613-3631, off by default).
- Target: wekan/wekan@8e2364a6e93a9f3d60cb73f0b1136c10acc10bc5
- Audit repo: steady41/oss-local-audit branch `agent205-wekan-c2` from agent202-wekan tip 9def585 (never pushed to agent202 branch). Commits: ca950bd skeleton, 799bff2 harness+workflow. Workflow also added to main (889d451, workflow-only) solely so GitHub allows workflow_dispatch; dispatch used `--ref agent205-wekan-c2`.
- Agent202 harness status: NO full Meteor harness. Agent202 proved upstream node harness (`test:unit:node` -> tests/run-node-suites.cjs, tests/*.test.cjs) executing real registered handlers via vm with semantics-mirroring stubs (tests-wekan-c1/agent202WekanC1.test.cjs). REUSED that pattern focused on the `searchUsers` Meteor method: execute REAL registered `searchUsers` + REAL `sanitizeUserForSearch` (server/models/users.js) + REAL `boardMemberRestriction` (server/lib/orgTeamRestriction.js, export-stripped) extracted via vm; ReactiveCache stubs mirror ReactiveCacheServer (getCurrentUser=Meteor.userAsync invocation user; getUsers=Users.find with the method's exact $or-regex selector, inclusive fields projection, limit 50, Mongo array-path semantics); role gate via REAL models/lib/invitationBoardPermission.js + boardRoleCapabilities.memberRoleOf. DDPRateLimiter 20/10s (users.js:94-98) code-inspected, not exercised.
- CI: iteration 1/2 PASSED first dispatch — run 49115862808 https://github.com/steady41/oss-local-audit/actions/runs/49115862808 (33s; upstream invitationBoardPermission suite 1 run 0 failed; agent205 suite direct + via run-node-suites both AGENT205_CONFIRMED). Pre-CI local run (downloaded node v22.14.0 in /tmp, copied server/+models/ at target ref) caught one harness bug (cross-realm RegExp instanceof) fixed before push; that fix is in 799bff2.
- Fixture: board BOARD_X members = attacker {isActive, isReadOnly} + board-admin member; victim instance user NOT on board, `ZZMARKER205` only in emails.address (marker .invalid domain; no other fixture username/fullname/email contains it); outsider non-member; siteadmin global admin non-member. Calls: attacker searchUsers('ZZMARKER205','BOARD_X') x1, outsider x1, siteadmin x1, anonymous x1.

## Booleans (AGENT205_RESULTS, CI run 49115862808; identical in local pre-run)

- attacker_role = "read-only"
- readonly_can_invite_default = False (real canInviteToBoard, default ['board-admin','normal'])
- default_roles_exclude_readonly = True
- searchUsers_calls_canInvite = False; searchUsers_calls_roleMayInvite = False; searchUsers_mentions_allowedRoles = False
- searchUsers_searches_emails_address = True; searchUsers_membership_gate = True (userId match + isActive only)
- restriction_default_off = True (real boardMemberRestriction({}) = {org:false, team:false})
- attacker_result_count = 1
- victim_email_returned_to_readonly = True
- victim_id_in_results = True; result_has_emails_address_field = True
- nonmember_denied = True (error "not-authorized")
- admin_result_count = 1; admin_search_finds_victim = True (sanity)
- anon_denied = True (error "not-logged-in")

## Boundary / caveats

- Method-level vm execution, same accepted boundary as agent202: NOT full Meteor+Mongo+DDP; DDP transport + DDPRateLimiter not exercised (single call per role made regardless). getUsers stub implements the exact selector/projection/limit the method passes with Mongo semantics; projection notably excludes emails.verified/isAdmin/authenticationMethod, so sanitize output in production carries emails.address (verified/admin flags absent unless projected) — claim's core (emails.address) unaffected.
- Org/team restriction, when enabled by an admin, would filter candidates (:3613-3631); default off tested. When enabled, still no roleMayInvite check in searchUsers — filtering is by shared org/team, not inviter role.
- Logs print booleans/counts only; no fixture email appears in CI logs (verified by grep). No prod, no secrets.

## Evidence

- ~/bugbounty/oss-local/03-evidence/agent205-wekan-c2/run49115862808/agent205-wekan-c2-log/{agent205-c2.log,agent205-upstream.log}
- CI run 49115862808 (above).
- Log: STEP0 skeleton pushed ca950bd on agent205-wekan-c2; local pre-run refuted-then-fixed harness stub (RegExp realm), re-run confirmed; CI iter1 confirmed.
- Blocked: no.
