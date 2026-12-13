# Agent205 WEKAN-C2-VERIFY — skeleton (STEP0)

- Verdict: PENDING
- Claim (agent187 §C2): `searchUsers(query, boardId)` server/models/users.js:3555-3633 requires only logged-in + active membership of named board (any role incl read-only viewer); regex-searches username/profile.fullname/emails.address instance-wide, returns sanitizeUserForSearch incl emails.address slice 5, rate-limited 20/10s; bypasses invite-role gate roleMayInvite default ['board-admin','normal'] (models/inviteToBoardRolesSettings.js:25-26); bounded by org/team restriction only if enabled (:3613-3631, off by default).
- Target: wekan/wekan (check tip in agent202 branch / local recon ~/bugbounty/oss-local/01-recon-81/wekan)
- Audit repo: steady41/oss-local-audit -> /tmp/opencode/oss-agent205 branch agent205-wekan-c2 FROM agent202-wekan tip (fetch+rebase; do not push to agent202 branch)
- Agent202 harness status: TBD (check workflow/test setup on agent202-wekan tip; reuse if proven, else attempt focused harness on searchUsers)
- CI: max 2 iterations. Fixture: board with viewer (read-only) attacker, victim NOT on board but instance user with ZZMARKER205 email; call searchUsers('ZZMARKER205', boardId) as attacker; controls: non-member denied?, admin search sanity. Single call respecting rate limit.
- Evidence: ~/bugbounty/oss-local/03-evidence/agent205-wekan-c2/
- Booleans: pending (victim_email_returned_to_readonly=?, result_count=?, nonmember_denied=?, admin_search_ok=?, roleMayInvite_bypassed_by_code=?)
- Blocked: no (yet)
- Print booleans only; no real emails beyond fixture marker domain in logs. No prod/secrets.

## Log
- STEP0 skeleton created (2026-12-13).
