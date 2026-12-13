// @ts-nocheck
// Agent194 CALCOM-C2-VERIFY — targeted unit test (copied by CI into calcom tree)
// Location in target: packages/trpc/server/routers/viewer/bookings/agent194-calcom-c2.test.ts
// Traced gate: confirm.handler.ts:166-177 `new BookingAccessService(prisma).doesUserIdHaveAccessToBooking({userId: ctx.user.id, bookingId})`
//   -> UNAUTHORIZED if false. Decline (confirmed:false, no payment, no recurring) reaches
//   confirm.handler.ts:422-430 `prisma.booking.update({where:{id:bookingId},data:{status:REJECTED,rejectionReason}})`.
// Service under test is REAL incl. its private PermissionCheckService stub (BookingAccessService.ts:6-10,
// checkPermission(){return true}); unlike upstream BookingAccessService.test.ts:55 we do NOT replace it.
// Only BookingRepository/UserRepository (service's data layer) and @calcom/prisma singleton + handler-only
// side-effect modules (emails/i18n/webhooks/credentials) are mocked.
// Boundary: handler-level unit, bypasses tRPC transport + authedProcedure session middleware (same caveat as agent188).
// Caveat (agent161): CE snapshot @ae027bb — if prod injects real EE PermissionCheckService, C2 may be dead there.
import { writeFileSync } from "node:fs";
import { join } from "node:path";

import { BookingStatus } from "@calcom/prisma/enums";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => {
  const bookingUpdate = vi.fn().mockResolvedValue({ id: 7001 });
  const bookingFindUniqueOrThrow = vi.fn();
  const bookingFindById = vi.fn();
  const bookingFindByUid = vi.fn();
  const userGetOrgAndTeams = vi.fn();
  const userIsAdminOfTeamOrParentOrg = vi.fn();
  const profileFindFirst = vi.fn().mockResolvedValue(null);
  const prismaMock = {
    booking: {
      findUniqueOrThrow: bookingFindUniqueOrThrow,
      update: bookingUpdate,
      updateMany: vi.fn().mockResolvedValue({ count: 0 }),
      findMany: vi.fn().mockResolvedValue([]),
      findFirst: vi.fn().mockResolvedValue(null),
      groupBy: vi.fn().mockResolvedValue([]),
    },
    profile: { findFirst: profileFindFirst },
    eventType: { findUnique: vi.fn().mockResolvedValue(null) },
  };
  return {
    prismaMock, bookingUpdate, bookingFindUniqueOrThrow, bookingFindById, bookingFindByUid,
    userGetOrgAndTeams, userIsAdminOfTeamOrParentOrg, profileFindFirst,
  };
});

vi.mock("@calcom/prisma", async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return { ...actual, default: hoisted.prismaMock, prisma: hoisted.prismaMock, customPrisma: () => hoisted.prismaMock };
});

vi.mock("@calcom/features/bookings/repositories/BookingRepository", () => ({
  BookingRepository: class {
    async findByIdIncludeEventType(a: unknown) { return hoisted.bookingFindById(a); }
    async findByUidIncludeEventType(a: unknown) { return hoisted.bookingFindByUid(a); }
  },
}));
vi.mock("@calcom/features/users/repositories/UserRepository", () => ({
  UserRepository: class {
    async getUserOrganizationAndTeams(a: unknown) { return hoisted.userGetOrgAndTeams(a); }
    async isAdminOfTeamOrParentOrg(a: unknown) { return hoisted.userIsAdminOfTeamOrParentOrg(a); }
  },
}));
vi.mock("@calcom/app-store/delegationCredential", () => ({ getUsersCredentialsIncludeServiceAccountKey: vi.fn().mockResolvedValue([]) }));
vi.mock("@calcom/app-store/locations", () => ({ getLocationValueForDB: () => ({}) }));
vi.mock("@calcom/emails/email-manager", () => ({ sendDeclinedEmailsAndSMS: vi.fn().mockResolvedValue(undefined) }));
vi.mock("@calcom/features/bookings/lib/getAllCredentialsForUsersOnEvent/getAllCredentials", () => ({ getAllCredentialsIncludeServiceAccountKey: vi.fn().mockResolvedValue([]) }));
vi.mock("@calcom/features/bookings/lib/getAssignmentReasonCategory", () => ({ getAssignmentReasonCategory: () => "x" }));
vi.mock("@calcom/features/bookings/lib/getCalEventResponses", () => ({ getCalEventResponses: () => ({}) }));
vi.mock("@calcom/features/bookings/lib/handleConfirmation", () => ({ handleConfirmation: vi.fn().mockResolvedValue(undefined) }));
vi.mock("@calcom/features/bookings/lib/handleWebhookTrigger", () => ({ handleWebhookTrigger: vi.fn().mockResolvedValue(undefined) }));
vi.mock("@calcom/features/bookings/lib/payment/processPaymentRefund", () => ({ processPaymentRefund: vi.fn().mockResolvedValue(undefined) }));
vi.mock("@calcom/features/eventtypes/di/EventTypeService.container", () => ({
  getEventTypeService: () => ({ shouldHideBrandingForEventType: vi.fn().mockResolvedValue(false) }),
}));
vi.mock("@calcom/lib/getOrgIdFromMemberOrTeamId", () => ({ default: vi.fn().mockResolvedValue(null) }));
vi.mock("@calcom/lib/getTeamIdFromEventType", () => ({ getTeamIdFromEventType: vi.fn().mockResolvedValue(2002) }));
vi.mock("@calcom/i18n/server", () => ({ getTranslation: vi.fn().mockResolvedValue((k: string) => k) }));
vi.mock("@calcom/lib/logger", () => ({
  default: { getSubLogger: () => ({ info: vi.fn(), warn: vi.fn(), error: vi.fn(), debug: vi.fn() }) },
}));

import { BookingAccessService } from "@calcom/features/bookings/services/BookingAccessService";
import { confirmHandler } from "./confirm.handler";

const booleans = {
  foreign_access_allowed: false,
  confirm_reached_update: false,
  stub_returns_true: false,
  host_allowed: false,
  organizer_allowed: false,
  anonymous_service_denied: false,
  anonymous_service_allowed: false,
  personal_foreign_denied: false,
  managed_parent_foreign_denied: false,
};

afterAll(() => {
  try { writeFileSync(join(process.cwd(), "agent194-booleans.json"), JSON.stringify(booleans, null, 2)); } catch {}
});

// Org-B team booking (victim): organizer 201, second host 202 (also attendee). ATT=999 Org-A only, not attendee/host/organizer.
const teamBookingForAccess = {
  id: 7001, uid: "victim-booking-uid", userId: 201,
  user: { id: 201, email: "organizer@orgb.example" },
  eventType: {
    teamId: 2002, parent: null,
    hosts: [
      { userId: 201, user: { email: "organizer@orgb.example" } },
      { userId: 202, user: { email: "host2@orgb.example" } },
    ],
    users: [{ id: 201, email: "organizer@orgb.example" }],
  },
  attendees: [
    { email: "organizer@orgb.example" },
    { email: "host2@orgb.example" },
    { email: "attendee@external.example" },
  ],
};

const handlerBooking = () => ({
  id: 7001, uid: "victim-booking-uid", title: "OrgB Team Meeting", description: null, customInputs: {},
  startTime: new Date("2026-12-20T10:00:00Z"), endTime: new Date("2026-12-20T10:30:00Z"),
  attendees: [{ name: "Att", email: "attendee@external.example", timeZone: "UTC", phoneNumber: null, locale: "en" }],
  eventTypeId: 9002, responses: {}, metadata: {}, userPrimaryEmail: "organizer@orgb.example",
  eventType: {
    id: 9002, teamId: 2002, recurringEvent: null, title: "OrgB Team Event", slug: "orgb-team", requiresConfirmation: true,
    currency: "usd", length: 30, description: null, price: 0, bookingFields: [], hideOrganizerEmail: false,
    hideCalendarNotes: false, hideCalendarEventDetails: false, disableGuests: false, disableCancelling: false,
    disableRescheduling: false, customReplyToEmail: null, seatsPerTimeSlot: null, seatsShowAttendees: false,
    metadata: {}, locations: [], team: { id: 2002, name: "OrgB Team", parentId: 1002, hideBranding: false, parent: { hideBranding: false } },
    customInputs: [], parentId: null, parent: null,
  },
  location: "", userId: 201,
  user: { id: 201, username: "orgb-organizer", email: "organizer@orgb.example", timeZone: "UTC", timeFormat: 24, name: "OrgB Organizer", destinationCalendar: null, locale: "en", hideBranding: false, profiles: [] },
  payment: [], destinationCalendar: null, paid: false, recurringEventId: null, status: BookingStatus.PENDING,
  smsReminderNumber: null, assignmentReason: [],
});

const attCtx = (id: number) => ({
  user: { id, email: "att@orga.example", username: "att", role: "MEMBER", uuid: `u-${id}`, destinationCalendar: null },
  traceContext: {},
});

beforeEach(() => {
  vi.clearAllMocks();
  hoisted.bookingFindById.mockResolvedValue(teamBookingForAccess);
  hoisted.bookingFindByUid.mockResolvedValue(teamBookingForAccess);
  hoisted.userGetOrgAndTeams.mockResolvedValue(null);
  hoisted.userIsAdminOfTeamOrParentOrg.mockResolvedValue(false);
  hoisted.bookingUpdate.mockResolvedValue({ id: 7001 });
  hoisted.profileFindFirst.mockResolvedValue(null);
  hoisted.bookingFindUniqueOrThrow.mockResolvedValue(handlerBooking());
});

describe("agent194 C2 BookingAccessService.doesUserIdHaveAccessToBooking (confirm.handler gate)", () => {
  it("foreign Org-A-only authed user 999: REAL stub grants access to Org-B team booking (Case 3)", async () => {
    const service = new BookingAccessService(hoisted.prismaMock as never);
    const stubResult = await (service as never).permissionCheckService.checkPermission({
      userId: 999, teamId: 2002, permission: "booking.readTeamBookings", fallbackRoles: ["OWNER", "ADMIN"],
    });
    booleans.stub_returns_true = stubResult === true;
    const result = await service.doesUserIdHaveAccessToBooking({ userId: 999, bookingId: 7001 });
    booleans.foreign_access_allowed = result === true;
    expect(stubResult).toBe(true);
    expect(result).toBe(true);
    expect(hoisted.bookingFindById).toHaveBeenCalledWith({ bookingId: 7001 });
  });

  it("foreign confirm decline: REAL confirmHandler passes gate and reaches prisma.booking.update REJECTED", async () => {
    const res = await confirmHandler({ ctx: attCtx(999) as never, input: { bookingId: 7001, confirmed: false, reason: "ZZMARKER-194", emailsEnabled: false } as never });
    booleans.confirm_reached_update = hoisted.bookingUpdate.mock.calls.length > 0;
    expect(res.status).toBe(BookingStatus.REJECTED);
    expect(hoisted.bookingUpdate).toHaveBeenCalledWith({
      where: { id: 7001 }, data: { status: BookingStatus.REJECTED, rejectionReason: "ZZMARKER-194" },
    });
  });

  it("control host/attendee-host 202 and organizer 201 allowed (Cases 1/2, before stub)", async () => {
    const service = new BookingAccessService(hoisted.prismaMock as never);
    const host = await service.doesUserIdHaveAccessToBooking({ userId: 202, bookingId: 7001 });
    const organizer = await service.doesUserIdHaveAccessToBooking({ userId: 201, bookingId: 7001 });
    booleans.host_allowed = host === true;
    booleans.organizer_allowed = organizer === true;
    expect(host).toBe(true);
    expect(organizer).toBe(true);
  });

  it("anonymous-shaped userId=0: service does NOT distinguish (upstream authedProcedure/BookingPbacGuard is the anon gate, cited)", async () => {
    const service = new BookingAccessService(hoisted.prismaMock as never);
    const result = await service.doesUserIdHaveAccessToBooking({ userId: 0, bookingId: 7001 });
    booleans.anonymous_service_allowed = result === true;
    booleans.anonymous_service_denied = result === false;
    expect(result).toBe(true); // documented: method takes a numeric id, no anon concept; real anon blocked before handler
  });

  it("contrast personal standalone booking: foreign user DENIED (fail-closed outside team Case 3)", async () => {
    hoisted.bookingFindById.mockResolvedValue({
      id: 7002, uid: "personal-uid", userId: 201,
      user: { id: 201, email: "organizer@orgb.example" }, eventType: null, attendees: [],
    });
    hoisted.userGetOrgAndTeams.mockResolvedValue(null);
    const service = new BookingAccessService(hoisted.prismaMock as never);
    const result = await service.doesUserIdHaveAccessToBooking({ userId: 999, bookingId: 7002 });
    booleans.personal_foreign_denied = result === false;
    expect(result).toBe(false);
  });

  it("contrast managed-parent booking: foreign denied via REAL isAdminOfTeamOrParentOrg=false (eventOwner-style check exists on this branch)", async () => {
    hoisted.bookingFindById.mockResolvedValue({
      id: 7003, uid: "managed-uid", userId: 201,
      user: { id: 201, email: "organizer@orgb.example" },
      eventType: { teamId: null, parent: { teamId: 2002 }, hosts: [], users: [] }, attendees: [],
    });
    hoisted.userIsAdminOfTeamOrParentOrg.mockResolvedValue(false);
    const service = new BookingAccessService(hoisted.prismaMock as never);
    const result = await service.doesUserIdHaveAccessToBooking({ userId: 999, bookingId: 7003 });
    booleans.managed_parent_foreign_denied = result === false;
    expect(result).toBe(false);
    expect(hoisted.userIsAdminOfTeamOrParentOrg).toHaveBeenCalledWith({ userId: 999, teamId: 2002 });
  });
});
