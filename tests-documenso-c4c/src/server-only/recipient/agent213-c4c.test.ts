// Agent213 verification of agent189 C4c (Documenso @ d95266f).
//
// Boundary (service level, labelled, as in agent197): the tRPC procedure
// findRecipientSuggestionsRoute (packages/trpc/server/recipient-router/
// find-recipient-suggestions.ts:12-29) is an authenticated wrapper whose
// handler returns getRecipientSuggestions({userId: ctx.user.id,
// teamId: ctx.teamId, query}) verbatim. This test invokes that exact service
// function with a mocked Prisma client. The tRPC/auth layer is NOT executed;
// statically ctx.teamId comes from the x-team-id header (agent189 §0/§4c).
//
// Mock fidelity: prisma.recipient.findMany evaluates the upstream-built
// where (envelope.team = buildTeamWhereQuery({teamId,userId}) at
// get-recipient-suggestions.ts:33-37, plus name/email OR filter) against
// fixture memberships, so a non-member caller gets [] from query 1 (no throw
// in this code path). prisma.organisationMember.findMany evaluates the
// upstream second where (:59-85: target user name/email OR, NOT id=caller,
// organisationGroupMembers.some.group.teamGroups.some.teamId=teamId) exactly
// as built — it contains no caller-membership predicate to evaluate.
// Fixture values stay in this file; only booleans are printed.
import { prisma } from '@documenso/prisma';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { getRecipientSuggestions } from './get-recipient-suggestions';

const MARKER = 'ZZMARKER213';
const CALLER_ID = 2002;
const CALLER_TEAMMATE_ID = 2005;
const VICTIM_ID = 3003;
const VICTIM_TEAMMATE_ID = 3004;
const VICTIM_TEAM = 42;
const CALLER_TEAM = 99;

const VICTIM_EMAIL = 'victim-zzmarker213@example.com';
const CALLER_TEAMMATE_EMAIL = 'caller-teammate@example.com';

const users = [
  { id: VICTIM_ID, name: `Victim ${MARKER}`, email: VICTIM_EMAIL },
  { id: CALLER_TEAMMATE_ID, name: `CallerTeammate ${MARKER}`, email: CALLER_TEAMMATE_EMAIL },
  { id: VICTIM_TEAMMATE_ID, name: 'VictimTeamMember', email: 'member42@example.com' },
  { id: CALLER_ID, name: 'Attacker', email: 'attacker@example.com' },
];

const memberships: Record<number, number[]> = {
  [VICTIM_TEAM]: [VICTIM_ID, VICTIM_TEAMMATE_ID],
  [CALLER_TEAM]: [CALLER_ID, CALLER_TEAMMATE_ID],
};

const recipientFixtures = [
  { name: 'Prior42', email: 'prior42@example.com', teamId: VICTIM_TEAM },
  { name: 'Prior99', email: 'prior99@example.com', teamId: CALLER_TEAM },
];

let capturedRecipientWhere: any;
let capturedOrgMemberWhere: any;

const matchesNameEmail = (row: { name: string; email: string }, orBranches: any[] | undefined) => {
  if (!orBranches) {
    return true;
  }
  return orBranches.some((branch: any) => {
    if (branch.name) {
      return row.name.toLowerCase().includes(String(branch.name.contains).toLowerCase());
    }
    if (branch.email) {
      return row.email.toLowerCase().includes(String(branch.email.contains).toLowerCase());
    }
    return false;
  });
};

const hasKeyDeep = (value: any, key: string): boolean => {
  if (!value || typeof value !== 'object') {
    return false;
  }
  return Object.entries(value).some(([k, v]) => k === key || hasKeyDeep(v, key));
};

const installMocks = () => {
  vi.mocked(prisma.recipient.findMany).mockReset();
  vi.mocked(prisma.organisationMember.findMany).mockReset();

  vi.mocked(prisma.recipient.findMany).mockImplementation(async ({ where }: any) => {
    capturedRecipientWhere = where;
    const teamId = where?.envelope?.team?.id;
    const userId =
      where?.envelope?.team?.teamGroups?.some?.organisationGroup?.organisationGroupMembers?.some
        ?.organisationMember?.userId;
    if (where?.envelope?.type !== 'DOCUMENT') {
      return [] as any;
    }
    // buildTeamWhereQuery predicate: only a member of that team matches.
    if (!(memberships[teamId] ?? []).includes(userId)) {
      return [] as any;
    }
    const seen = new Set<string>();
    return recipientFixtures
      .filter((r) => r.teamId === teamId && matchesNameEmail(r, where.OR))
      .filter((r) => (seen.has(r.email) ? false : (seen.add(r.email), true)))
      .slice(0, 5)
      .map((r) => ({ name: r.name, email: r.email, envelope: { createdAt: new Date(0) } })) as any;
  });

  vi.mocked(prisma.organisationMember.findMany).mockImplementation(async ({ where, take }: any) => {
    capturedOrgMemberWhere = where;
    const teamId = where?.organisationGroupMembers?.some?.group?.teamGroups?.some?.teamId;
    const notId = where?.user?.NOT?.id;
    return users
      .filter((u) => u.id !== notId)
      .filter((u) => (memberships[teamId] ?? []).includes(u.id))
      .filter((u) => matchesNameEmail(u, where?.user?.OR))
      .slice(0, take ?? 5)
      .map((u) => ({ user: { email: u.email, name: u.name } })) as any;
  });
};

describe('agent213 C4c: recipient suggestions cross-team enumeration', () => {
  beforeEach(() => {
    installMocks();
  });

  it('non-member caller with victim teamId receives victim team member suggestion', async () => {
    const result: any[] = await getRecipientSuggestions({
      userId: CALLER_ID,
      teamId: VICTIM_TEAM,
      query: MARKER,
    });

    const firstQueryHasCallerPredicate =
      capturedRecipientWhere?.envelope?.team?.id === VICTIM_TEAM &&
      capturedRecipientWhere?.envelope?.team?.teamGroups?.some?.organisationGroup
        ?.organisationGroupMembers?.some?.organisationMember?.userId === CALLER_ID;

    const secondQueryHasNoCallerPredicate = !hasKeyDeep(capturedOrgMemberWhere, 'userId');

    const foreignSuggestionsReturned = result.length > 0;
    const victimEmailPresent = result.some((r) => r.email === VICTIM_EMAIL);

    console.log(
      `AGENT213_RESULTS ${JSON.stringify({
        foreign_suggestions_returned: foreignSuggestionsReturned,
        victim_email_present: victimEmailPresent,
      })}`,
    );

    expect(firstQueryHasCallerPredicate).toBe(true);
    expect(secondQueryHasNoCallerPredicate).toBe(true);
    expect(foreignSuggestionsReturned).toBe(true);
    expect(victimEmailPresent).toBe(true);
  });

  it('controls: member caller succeeds legitimately; caller-team query returns only caller team members', async () => {
    const memberResult: any[] = await getRecipientSuggestions({
      userId: VICTIM_TEAMMATE_ID,
      teamId: VICTIM_TEAM,
      query: MARKER,
    });
    const memberVictimPresent = memberResult.some((r) => r.email === VICTIM_EMAIL);

    const callerTeamResult: any[] = await getRecipientSuggestions({
      userId: CALLER_ID,
      teamId: CALLER_TEAM,
      query: MARKER,
    });
    const callerTeammatePresent = callerTeamResult.some((r) => r.email === CALLER_TEAMMATE_EMAIL);
    const callerTeamVictimAbsent = !callerTeamResult.some((r) => r.email === VICTIM_EMAIL);
    const callerTeamOnlyOk = callerTeammatePresent && callerTeamVictimAbsent;

    const memberControlOk = memberVictimPresent && callerTeamOnlyOk;

    console.log(`AGENT213_RESULTS ${JSON.stringify({ member_control_ok: memberControlOk })}`);

    expect(memberVictimPresent).toBe(true);
    expect(callerTeammatePresent).toBe(true);
    expect(callerTeamVictimAbsent).toBe(true);
    expect(memberControlOk).toBe(true);
  });
});
