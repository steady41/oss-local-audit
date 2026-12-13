# Agent213 — Documenso C4c verify (agent189 §C4c)

Claim: `recipient.suggestions.find` enumerates any team's member name+email.
The service `getRecipientSuggestions`
(`packages/lib/server-only/recipient/get-recipient-suggestions.ts`) has two
queries: the first (:33-37) enforces caller membership via
`buildTeamWhereQuery({teamId, userId})` on `envelope.team`, but the second
(:59-85) filters only by the *target* members' `teamGroups.some{teamId}` (+
name/email substring, NOT id=caller) with no caller-membership predicate on
that team. Procedure `find-recipient-suggestions.ts:12-29` passes
header-derived `ctx.teamId`/`ctx.user.id` verbatim. Upstream ref
`d95266f575cc37c1b1e154273ff474c680b41ed4` (v2.23.0).

## Harness boundary (service level, as agent197)

- Files under `src/` are byte-for-byte copies of upstream `packages/lib/...`
  files at the pinned ref; CI diff-checks every copy against a fresh upstream
  checkout. Only import resolution differs: `@documenso/prisma` aliased to
  `stubs/prisma.ts` (test-installed `vi.fn()`s), `@prisma/client` aliased to
  `stubs/prisma-client.ts` (schema enum literals + `Prisma.QueryMode`).
- `src/server-only/recipient/agent213-c4c.test.ts` calls the real service
  `getRecipientSuggestions` with mocked Prisma that *evaluates* the
  upstream-built wheres against fixtures: `recipient.findMany` applies the
  `buildTeamWhereQuery` membership predicate (non-member → `[]`, no throw in
  this code path) plus the name/email OR filter; `organisationMember.findMany`
  applies the second where exactly as built (target teamId + name/email OR,
  NOT id=caller) — there is no caller predicate in it to evaluate, and the
  test asserts that from the captured where.
- Attack: caller (authenticated, not a victim-team member) + `teamId=victim
  team` + query `ZZMARKER213` → victim suggestion returned.
  Controls: a victim-team member caller gets the same suggestion legitimately;
  the attacker with `teamId=` their own team gets only their own team's
  member (victim absent).
- tRPC `authenticatedProcedure` wrapper is not executed; statically it passes
  `ctx.teamId`/`ctx.user.id` to this service (find-recipient-suggestions.ts).
- Sanity first: upstream `src/utils/recipient-queries.test.ts` (verbatim).

Run (Node >= 24, npm pinned 11.19.1 upstream):

```
npm ci
npm run test:sanity
npm run test:c4c
```

Booleans printed as `AGENT213_RESULTS {...}`: `foreign_suggestions_returned`,
`victim_email_present`, `member_control_ok`. Fixture name/email values live
only in the test file; logs print booleans only.

Verdict: confirmed-unit — CI run 49116279286 (iteration 1, success):
`foreign_suggestions_returned=true`, `victim_email_present=true`,
`member_control_ok=true`.
