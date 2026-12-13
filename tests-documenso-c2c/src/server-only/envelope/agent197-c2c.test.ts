// Agent197 verification of agent189 C2c (Documenso @ d95266f).
//
// Boundary (Plan A at service level, labelled): the tRPC procedure
// `envelope.get` (packages/trpc/server/envelope-router/get-envelope.ts) is an
// 8-line authenticated wrapper whose query handler returns
// `getEnvelopeById({userId: ctx.user.id, teamId: ctx.teamId, ...})` verbatim
// under output schema ZEnvelopeSchema (recipients = ZEnvelopeRecipientLiteSchema,
// which picks `token: true`). This test invokes that exact service function
// with a mocked Prisma client. The tRPC layer and its output-schema parse are
// NOT executed; statically the schema picks (keeps) `token`, so service output
// is the value the procedure returns.
//
// List control boundary: `findEnvelopes` (the list procedure) builds a Kysely
// query (kyselyPrisma.$kysely) before hydrating rows and then calls
// maskRecipientTokensForDocument({document, user}) at find-envelopes.ts:287.
// The Kysely half is too intertwined for this harness, so the control calls
// that exact mask function on the same fixture row, as the list code does.
//
// Mock fidelity: prisma.envelope.findFirst evaluates the where input the
// upstream code builds (base id + OR branches) against the single fixture row
// instead of unconditionally returning it, and the captured where inputs are
// asserted. prisma.team.findFirst returns the membership row for the caller
// (teamGroups with teamRole MEMBER) and captures buildTeamWhereQuery's where.
import { prisma } from '@documenso/prisma';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { maskRecipientTokensForDocument } from '../../utils/mask-recipient-tokens-for-document';
import { getEnvelopeById } from './get-envelope-by-id';

const TOKEN = 'ZZMARKER197';
const OWNER_ID = 1001;
const ATTACKER_ID = 2002;
const TEAM_ID = 42;
const ENVELOPE_ID = 'envelope_abc123';
const RECIPIENT_EMAIL = 'victim-signer@example.com';
const ATTACKER_EMAIL = 'attacker@example.com';

const fixtureEnvelope = {
  id: ENVELOPE_ID,
  userId: OWNER_ID,
  teamId: TEAM_ID,
  visibility: 'EVERYONE',
  status: 'PENDING',
  type: 'DOCUMENT',
  user: { id: OWNER_ID, name: 'Owner', email: 'owner@example.com' },
  recipients: [
    {
      id: 501,
      envelopeId: ENVELOPE_ID,
      role: 'SIGNER',
      token: TOKEN,
      email: RECIPIENT_EMAIL,
      name: 'Victim Signer',
      readStatus: 'NOT_OPENED',
      signingStatus: 'NOT_SIGNED',
      sendStatus: 'NOT_SENT',
    },
  ],
  fields: [],
  contents: [],
  envelopeItems: [],
  documentMeta: null,
  folder: null,
  team: { id: TEAM_ID, url: 'team' },
  directLink: null,
};

let capturedTeamWhere: any;
let capturedEnvelopeWhere: any;

const installMocks = () => {
  vi.mocked(prisma.team.findFirst).mockReset();
  vi.mocked(prisma.envelope.findFirst).mockReset();

  vi.mocked(prisma.team.findFirst).mockImplementation(async ({ where }: any) => {
    capturedTeamWhere = where;
    return {
      id: TEAM_ID,
      teamEmail: null,
      teamGroups: [{ teamRole: 'MEMBER' }],
      teamGlobalSettings: {},
      organisation: { organisationGlobalSettings: {} },
    } as any;
  });

  vi.mocked(prisma.envelope.findFirst).mockImplementation(async ({ where }: any) => {
    capturedEnvelopeWhere = where;
    if (where?.id !== ENVELOPE_ID) {
      return null;
    }
    const allowed = (where.OR ?? []).some((branch: any) => {
      if ('userId' in branch) {
        return fixtureEnvelope.userId === branch.userId;
      }
      if (branch.visibility) {
        return branch.teamId === fixtureEnvelope.teamId && branch.visibility.in.includes(fixtureEnvelope.visibility);
      }
      if (branch.user) {
        return fixtureEnvelope.user.email === branch.user.email;
      }
      return false;
    });
    return allowed ? (JSON.parse(JSON.stringify(fixtureEnvelope)) as any) : null;
  });
};

describe('agent197 C2c: single-get (getEnvelopeById) vs list mask', () => {
  beforeEach(() => {
    installMocks();
  });

  it('MEMBER non-owner of EVERYONE-visibility envelope receives recipient token unmasked', async () => {
    const result: any = await getEnvelopeById({
      userId: ATTACKER_ID,
      teamId: TEAM_ID,
      id: { type: 'envelopeId', id: ENVELOPE_ID },
      type: null,
    });

    // Membership query was built for the attacker (buildTeamWhereQuery shape).
    expect(
      capturedTeamWhere?.teamGroups?.some?.organisationGroup?.organisationGroupMembers?.some?.organisationMember
        ?.userId,
    ).toBe(ATTACKER_ID);

    // The authorization where the service built: branch 2 is the team branch and,
    // for a MEMBER, TEAM_DOCUMENT_VISIBILITY_MAP[MEMBER] is exactly [EVERYONE].
    expect(capturedEnvelopeWhere?.OR?.[1]?.teamId).toBe(TEAM_ID);
    expect(capturedEnvelopeWhere?.OR?.[1]?.visibility?.in).toEqual(['EVERYONE']);

    const callerIsNonownerMember =
      ATTACKER_ID !== OWNER_ID &&
      fixtureEnvelope.visibility === 'EVERYONE' &&
      (capturedEnvelopeWhere?.OR?.[1]?.visibility?.in ?? []).join(',') === 'EVERYONE';

    const singleTokenLeaked = result?.recipients?.[0]?.token === TOKEN;

    console.log(
      `AGENT197_RESULTS ${JSON.stringify({ single_token_leaked: singleTokenLeaked, caller_is_nonowner_member: callerIsNonownerMember })}`,
    );

    expect(callerIsNonownerMember).toBe(true);
    expect(result.recipients[0].token).toBe(TOKEN);
    expect(result.recipients[0].email).toBe(RECIPIENT_EMAIL);
  });

  it('list-path mask strips the same token for the non-owner MEMBER (owner keeps it)', () => {
    const fixtureRow = JSON.parse(JSON.stringify(fixtureEnvelope));

    const maskedAttacker: any = maskRecipientTokensForDocument({
      document: fixtureRow,
      user: { id: ATTACKER_ID, email: ATTACKER_EMAIL } as any,
    });
    // find-envelopes.ts maps envelope.Recipient back to `recipients`.
    const listTokenMasked = maskedAttacker?.Recipient?.[0]?.token === '';

    console.log(`AGENT197_RESULTS ${JSON.stringify({ list_token_masked: listTokenMasked })}`);
    expect(listTokenMasked).toBe(true);
    expect(maskedAttacker.Recipient[0].token).toBe('');

    // Discrimination control: the mask is not blanket-stripping; the owner keeps the token.
    const maskedOwner: any = maskRecipientTokensForDocument({
      document: JSON.parse(JSON.stringify(fixtureEnvelope)),
      user: { id: OWNER_ID, email: 'owner@example.com' } as any,
    });
    expect(maskedOwner.Recipient[0].token).toBe(TOKEN);
  });

  it('control: mismatched teamId is rejected before the envelope query', async () => {
    await expect(
      getEnvelopeById({
        userId: ATTACKER_ID,
        teamId: 999,
        id: { type: 'envelopeId', id: ENVELOPE_ID },
        type: null,
      }),
    ).rejects.toThrow();

    expect(vi.mocked(prisma.envelope.findFirst)).not.toHaveBeenCalled();
  });
});
