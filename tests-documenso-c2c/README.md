# agent197 — Documenso C2c verify (agent189 §C2c)

Claim: single-get envelope endpoints return every recipient's signing token
(`token: true` in `ZRecipientLiteSchema`, `packages/lib/types/recipient.ts:52`)
unmasked to a non-owner team MEMBER on an EVERYONE-visibility envelope, while
list endpoints mask via `maskRecipientTokensForDocument`
(`packages/lib/utils/mask-recipient-tokens-for-document.ts`). Upstream ref
`d95266f575cc37c1b1e154273ff474c680b41ed4` (v2.23.0).

## Harness boundary (Plan A at service level)

- Files under `src/` are byte-for-byte copies of upstream `packages/lib/...`
  files at the pinned ref; CI diff-checks every copy against a fresh upstream
  checkout before running. Only import-specifier resolution differs:
  `@documenso/prisma` (client constructor) and `@prisma/client` (needs
  `prisma generate`) are aliased to `stubs/`; enum values are the schema
  literals from `packages/prisma/schema.prisma`.
- `src/server-only/envelope/agent197-c2c.test.ts` calls the real service
  function behind `envelope.get`, `getEnvelopeById`, with a mocked Prisma
  client whose `envelope.findFirst` evaluates the upstream-built where input
  (base id + OR branches) against one fixture row
  (owner 1001, attacker MEMBER 2002, team 42, visibility EVERYONE, status
  PENDING, recipient token `ZZMARKER197`). The tRPC wrapper and its
  `ZEnvelopeSchema` output parse are not executed; statically the schema
  picks `token`, so service output is what the procedure returns.
- List control: `findEnvelopes` first builds a Kysely query
  (`kyselyPrisma.$kysely`, too intertwined here) then calls
  `maskRecipientTokensForDocument({document, user})` (find-envelopes.ts:287).
  The control calls that exact function on the same fixture row.
- Sanity first: upstream `src/utils/recipient-queries.test.ts` (verbatim).

Run (Node >= 24 as upstream `engines` requires; npm pinned to upstream
`packageManager` 11.19.1):

```
npm ci
npm run test:sanity
npm run test:c2c
```

Booleans printed as `AGENT197_RESULTS {...}`: `single_token_leaked`,
`list_token_masked`, `caller_is_nonowner_member`.
