// @ts-nocheck
// Agent200 CALCOM-C3C4-VERIFY — ONE targeted vitest file (copied by CI into calcom tree)
// Location in target: packages/trpc/server/routers/viewer/eventTypes/__tests__/agent200-calcom-c3c4.test.ts
// C3: heavy/_router.ts:11-18 authedProcedure.create -> createHandler (heavy/create.handler.ts).
//   Its private PermissionCheckService stub (:13-18, checkPermission=>true) is the org gate
//   (:64-71) and team gate (:107-114). REAL handler + REAL EventTypeRepository.create
//   (eventTypeRepository.ts:154-161) over mocked ctx.prisma.eventType.create.
// C4: publicViewer/event.handler.ts -> EventRepository.getPublicEvent -> getPublicEvent().
//   Its private stub (getPublicEvent.ts:28-39) drives canViewPrivateTeamMembers (:542-560);
//   private team + !canView clears users/subsetOfUsers (:562-564). REAL getPublicEvent over
//   mocked prisma (eventType.findFirst returning a select-faithful event: userSelect :44-68
//   has NO email field) + mocked UserRepository data-layer (enrich* adds profile only).
// Boundary: handler/service-level unit, bypasses tRPC transport, authedProcedure session
//   middleware and zod parsing (same caveat as agent188/194). Booleans only in output file:
//   no member names/emails are written or logged.
// Caveat (agent161): CE snapshot @ae027bb — if prod injects real EE PermissionCheckService, C3/C4 may be dead there.
import { writeFileSync } from "node:fs";
import { join } from "node:path";

import { SchedulingType } from "@calcom/prisma/enums";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => {
  const eventTypeCreate = vi.fn();
  const orgSettingsFindUnique = vi.fn();
  const c3PrismaMock = {
    eventType: { create: eventTypeCreate },
    organizationSettings: { findUnique: orgSettingsFindUnique },
  };
  const eventTypeFindFirst = vi.fn();
  const scheduleFindUnique = vi.fn();
  const teamFindFirst = vi.fn();
  const c4PrismaMock = {
    eventType: { findFirst: eventTypeFindFirst, findUniqueOrThrow: vi.fn() },
    schedule: { findUnique: scheduleFindUnique, findUniqueOrThrow: vi.fn() },
    team: { findFirst: teamFindFirst, findFirstOrThrow: vi.fn() },
  };
  return { c3PrismaMock, eventTypeCreate, orgSettingsFindUnique, c4PrismaMock, eventTypeFindFirst, scheduleFindUnique, teamFindFirst };
});

vi.mock("@calcom/prisma", async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return { ...actual, default: hoisted.c3PrismaMock, prisma: hoisted.c3PrismaMock, customPrisma: () => hoisted.c3PrismaMock };
});

vi.mock("@calcom/app-store/_utils/getDefaultLocations", () => ({
  getDefaultLocations: vi.fn().mockResolvedValue([{ type: "inPerson", address: "x" }]),
}));

// Data-layer only: preserve the other named export EventTypeRepository imports
// (withSelectedCalendars) as identity; enrich* adds a profile, passes user fields through.
vi.mock("@calcom/features/users/repositories/UserRepository", () => {
  const profileFor = (u: Record<string, unknown>) => ({
    id: (u.id as number) + 5000,
    userId: u.id,
    username: u.username,
    organizationId: 1002,
    organization: { id: 1002, name: "OrgB", slug: "orgb", bannerUrl: null, organizationSettings: { disableAutofillOnBookingPage: false } },
  });
  class UserRepository {
    async enrichUsersWithTheirProfiles(users: Record<string, unknown>[]) {
      return users.map((u) => ({ ...u, nonProfileUsername: u.username, profile: profileFor(u) }));
    }
    async enrichUserWithItsProfile({ user }: { user: Record<string, unknown> }) {
      return { ...user, nonProfileUsername: user.username, profile: profileFor(user) };
    }
  }
  return { UserRepository, withSelectedCalendars: (u: unknown) => u };
});

import { getPublicEvent } from "../../../../../../features/eventtypes/lib/getPublicEvent";
import { createHandler } from "../heavy/create.handler";

const booleans = {
  // C3
  c3_foreign_create_reached_prisma_teamB: false,
  c3_foreign_create_permission_error: false,
  c3_foreign_no_org_create_reached_prisma_teamB: false,
  c3_own_team_create_reached_prisma: false,
  // C4 (subsetOfUsers is the gate-controlled field)
  member_count_in_output: 0,
  members_present_in_output: false,
  names_present_in_output: false,
  emails_present: false,
  c4_authed_subset_present: false,
  c4_anon_subset_present: false,
  c4_anon_subset_empty: false,
  c4_anon_hosts_present: false,
};

afterAll(() => {
  try { writeFileSync(join(process.cwd(), "agent200-booleans.json"), JSON.stringify(booleans, null, 2)); } catch {}
});

// ATT: authenticated user id=999, MEMBER of Org-A (organizationId=1001) only.
// Not a member/admin of Org-B team 2002, not of own-team control 2009's parent org beyond Org-A.
const attUser = (organizationId: number | null) => ({
  id: 999,
  role: "MEMBER",
  organizationId,
  organization: { isOrgAdmin: false },
  profile: { id: 8801 },
  metadata: {},
  email: "att@orga.example",
});

const teamIdOfCreateArg = (call: unknown[]): number | null => {
  const arg = call?.[0] as Record<string, unknown>;
  const data = arg?.data as Record<string, unknown>;
  const team = data?.team as { connect?: { id?: number } } | undefined;
  return (team?.connect?.id ?? data?.teamId ?? null) as number | null;
};

const c3Input = (teamId: number) => ({
  title: "ZZMARKER-200",
  slug: "zzmarker-200",
  description: null,
  length: 30,
  hidden: false,
  teamId,
  schedulingType: SchedulingType.ROUND_ROBIN,
  locations: [{ type: "inPerson", address: "x", displayLocationPublicly: true }],
  metadata: {},
  scheduleId: undefined,
  calVideoSettings: undefined,
});

// Select-faithful host/owner user (getPublicEvent.ts userSelect :44-68): NO email field.
const hostUser = (id: number, username: string, name: string) => ({
  id,
  avatarUrl: null,
  username,
  name,
  weekStart: "Monday",
  brandColor: "#292929",
  darkBrandColor: "#292929",
  theme: null,
  metadata: {},
  organization: {
    id: 1002,
    name: "OrgB",
    slug: "orgb",
    bannerUrl: null,
    organizationSettings: { disableAutofillOnBookingPage: false },
  },
  defaultScheduleId: 555,
});

const privateTeamEvent = () => {
  const h1 = hostUser(201, "orgb-member-one", "OrgB Member One");
  const h2 = hostUser(202, "orgb-member-two", "OrgB Member Two");
  return {
    id: 9102,
    title: "OrgB Private Meeting",
    description: "private team event",
    interfaceLanguage: "en",
    eventName: null,
    slug: "orgb-meeting",
    isInstantEvent: false,
    instantMeetingParameters: [],
    schedulingType: "ROUND_ROBIN",
    length: 30,
    locations: [],
    enablePerHostLocations: false,
    customInputs: [],
    disableGuests: false,
    metadata: {},
    lockTimeZoneToggleOnBookingPage: false,
    lockedTimeZone: null,
    requiresConfirmation: false,
    autoTranslateDescriptionEnabled: false,
    fieldTranslations: [],
    requiresBookerEmailVerification: false,
    recurringEvent: null,
    price: 0,
    currency: "usd",
    seatsPerTimeSlot: null,
    disableCancelling: false,
    disableRescheduling: false,
    minimumRescheduleNotice: 1440,
    allowReschedulingCancelledBookings: true,
    seatsShowAvailabilityCount: true,
    bookingFields: [],
    teamId: 2002,
    team: {
      parentId: 1002,
      metadata: {},
      brandColor: "#292929",
      darkBrandColor: "#292929",
      slug: "orgb-team",
      name: "OrgB Team",
      logoUrl: null,
      theme: null,
      hideTeamProfileLink: false,
      parent: { slug: "orgb", name: "OrgB", bannerUrl: null, logoUrl: null, organizationSettings: { disableAutofillOnBookingPage: false } },
      isPrivate: true,
      organizationSettings: { disableAutofillOnBookingPage: false },
    },
    successRedirectUrl: null,
    forwardParamsSuccessRedirect: null,
    hosts: [{ user: h1 }, { user: h2 }],
    owner: h1,
    schedule: { id: 555, timeZone: "UTC" },
    instantMeetingSchedule: null,
    periodType: "UNLIMITED",
    periodDays: 30,
    periodStartDate: null,
    periodEndDate: null,
    hidden: false,
    assignAllTeamMembers: true,
    rescheduleWithSameRoundRobinHost: false,
    parent: null,
  };
};

beforeEach(() => {
  vi.clearAllMocks();
  hoisted.eventTypeCreate.mockResolvedValue({ id: 9201 });
  hoisted.orgSettingsFindUnique.mockResolvedValue(null);
  hoisted.eventTypeFindFirst.mockResolvedValue(privateTeamEvent());
  hoisted.scheduleFindUnique.mockResolvedValue(null);
  hoisted.teamFindFirst.mockResolvedValue(null);
});

describe("agent200 C3 heavy/create.handler foreign team create", () => {
  it("foreign: Org-A-only authed user (999, MEMBER, not Org-B) reaches prisma.eventType.create with teamId=2002, no permission error", async () => {
    let threw = false;
    try {
      const res = await createHandler({ ctx: { user: attUser(1001), prisma: hoisted.c3PrismaMock } as never, input: c3Input(2002) as never });
      expect(res?.eventType).toBeTruthy();
    } catch {
      threw = true;
    }
    booleans.c3_foreign_create_permission_error = threw;
    booleans.c3_foreign_create_reached_prisma_teamB =
      !threw && hoisted.eventTypeCreate.mock.calls.length > 0 && teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0]) === 2002;
    expect(threw).toBe(false);
    expect(hoisted.eventTypeCreate).toHaveBeenCalledTimes(1);
    expect(teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0])).toBe(2002);
  });

  it("foreign isolated team-branch: same ATT with organizationId=null (org gate skipped, team stub at :107 alone) still reaches create teamId=2002", async () => {
    let threw = false;
    try {
      await createHandler({ ctx: { user: attUser(null), prisma: hoisted.c3PrismaMock } as never, input: c3Input(2002) as never });
    } catch {
      threw = true;
    }
    booleans.c3_foreign_no_org_create_reached_prisma_teamB =
      !threw && hoisted.eventTypeCreate.mock.calls.length > 0 && teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0]) === 2002;
    expect(threw).toBe(false);
    expect(teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0])).toBe(2002);
  });

  it("control own-team: same ATT creating in own Org-A team 2009 reaches prisma.eventType.create with teamId=2009", async () => {
    await createHandler({ ctx: { user: attUser(1001), prisma: hoisted.c3PrismaMock } as never, input: c3Input(2009) as never });
    booleans.c3_own_team_create_reached_prisma =
      hoisted.eventTypeCreate.mock.calls.length > 0 && teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0]) === 2009;
    expect(hoisted.eventTypeCreate).toHaveBeenCalledTimes(1);
    expect(teamIdOfCreateArg(hoisted.eventTypeCreate.mock.calls[0])).toBe(2009);
  });
});

describe("agent200 C4 getPublicEvent private-team members", () => {
  // publicViewer/event.handler.ts -> EventRepository.getPublicEvent(input, userId)
  //   -> getPublicEvent(username, eventSlug, isTeamEvent, org, prisma, fromRedirect, currentUserId, fetchAllUsers)
  const callPublicEvent = (currentUserId: number | undefined) =>
    getPublicEvent("orgb-team", "orgb-meeting", true, null, hoisted.c4PrismaMock as never, false, currentUserId, true);

  it("authed non-member 999: private-team subsetOfUsers present (stub canView=true at :545), names present, emails absent (select has no email)", async () => {
    const out = await callPublicEvent(999);
    const subset = (out?.subsetOfUsers ?? []) as Record<string, unknown>[];
    const allUsers = (out?.users ?? []) as Record<string, unknown>[];
    booleans.member_count_in_output = subset.length;
    booleans.members_present_in_output = subset.length > 0;
    booleans.c4_authed_subset_present = subset.length > 0 && allUsers.length > 0;
    booleans.names_present_in_output = subset.some((u) => typeof u.name === "string" && (u.name as string).length > 0);
    const serialized = JSON.stringify({ subset, users: allUsers, hosts: out?.hosts ?? [], subsetOfHosts: out?.subsetOfHosts ?? [] });
    booleans.emails_present = /[^\s"@]+@[^\s"@]+\.[^\s"@]+/.test(serialized);
    expect(subset.length).toBe(2);
    expect(booleans.names_present_in_output).toBe(true);
    expect(booleans.emails_present).toBe(false);
  });

  it("anonymous control (currentUserId undefined): subsetOfUsers cleared to [] by private-team gate :562-564 (subsetOfHosts spread is recorded separately)", async () => {
    const out = await callPublicEvent(undefined);
    const subset = (out?.subsetOfUsers ?? []) as Record<string, unknown>[];
    booleans.c4_anon_subset_present = subset.length > 0;
    booleans.c4_anon_subset_empty = subset.length === 0;
    booleans.c4_anon_hosts_present = ((out?.subsetOfHosts ?? []) as unknown[]).length > 0;
    expect(subset.length).toBe(0);
    expect(out?.users ?? []).toEqual([]);
  });
});
