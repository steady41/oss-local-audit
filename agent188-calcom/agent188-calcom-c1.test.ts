// Agent188 CALCOM-C1-VERIFY — targeted unit test (copied by CI into calcom tree)
// Location in target: packages/trpc/server/routers/viewer/eventTypes/__tests__/agent188-calcom-c1.test.ts
// Boundary: follows existing util.test.ts pattern — extracts the LAST middleware of
// createEventPbacProcedure / eventOwnerProcedure and calls it directly with a mocked ctx
// (bypasses tRPC transport + authedProcedure session middleware + zod input parsing).
// The middleware `next` for delete cases invokes the REAL deleteHandler from
// ../delete.handler (whose only prisma access is the mocked @calcom/prisma singleton),
// so "reached prisma" below means deleteHandler actually called prisma.eventType.delete.
// This is handler-level unit confirmation, not a live HTTP/tRPC e2e and not a DB test.
// Caveat (agent161): CE snapshot @ae027bb — if prod injects real EE PermissionCheckService, C1 may be dead there.
import { writeFileSync } from "node:fs";
import { join } from "node:path";

import { MembershipRole } from "@calcom/prisma/enums";
import { TRPCError } from "@trpc/server";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => {
  const eventTypeFindUnique = vi.fn();
  const eventTypeDelete = vi.fn().mockResolvedValue({ id: 9002 });
  const eventTypeUpdate = vi.fn().mockResolvedValue({ id: 9002 });
  const eventTypeCustomInputDeleteMany = vi.fn().mockResolvedValue({ count: 0 });
  const prismaMock = {
    eventType: {
      findUnique: eventTypeFindUnique,
      delete: eventTypeDelete,
      update: eventTypeUpdate,
    },
    eventTypeCustomInput: { deleteMany: eventTypeCustomInputDeleteMany },
  };
  return { prismaMock, eventTypeFindUnique, eventTypeDelete, eventTypeUpdate, eventTypeCustomInputDeleteMany };
});

// Replace only the prisma singleton (default + named + customPrisma) used by
// delete.handler and ctx.prisma; keep every other real export (selects etc.)
// that transitive imports (UserRepository etc.) may bind at import time.
vi.mock("@calcom/prisma", async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return {
    ...actual,
    default: hoisted.prismaMock,
    prisma: hoisted.prismaMock,
    customPrisma: () => hoisted.prismaMock,
  };
});

import { createEventPbacProcedure, eventOwnerProcedure } from "../util";
import { deleteHandler } from "../delete.handler";

const booleans = {
  foreign_delete_reached_prisma: false,
  stub_returns_true: false,
  personal_own_delete_reached_prisma: false,
  personal_foreign_denied: false,
  eventOwner_foreign_denied: false,
  foreign_update_gate_passed: false,
};

afterAll(() => {
  try {
    writeFileSync(join(process.cwd(), "agent188-booleans.json"), JSON.stringify(booleans, null, 2));
  } catch {
    // file is best-effort evidence; test names/assertions are primary
  }
});

// ATT: authenticated user id=999, MEMBER of Org-A only. Not in Org-B team members [201,202].
const ATT = { id: 999, profile: { upId: "user-999" } };
const mockCtx = { user: ATT, session: { user: { id: 999 } }, prisma: hoisted.prismaMock };

const foreignTeamEvent = {
  id: 9002,
  userId: null,
  teamId: 2002, // Org-B team
  users: [] as { id: number }[],
  team: { members: [{ userId: 201 }, { userId: 202 }] },
};

type MW = (opts: Record<string, unknown>) => Promise<unknown>;
// Same extraction trick as existing util.test.ts getMiddleware()
const getMiddleware = (procedure: unknown): MW => {
  const p = procedure as { _def: { middlewares: MW[] } };
  return p._def.middlewares[p._def.middlewares.length - 1];
};

const mwCall = (mw: MW, input: Record<string, unknown>, next: () => Promise<unknown>) =>
  mw({
    ctx: mockCtx,
    input,
    next,
    path: "test",
    type: "mutation",
    getRawInput: async () => ({}),
    meta: undefined,
  });

beforeEach(() => {
  vi.clearAllMocks();
  hoisted.eventTypeDelete.mockResolvedValue({ id: 9002 });
  hoisted.eventTypeCustomInputDeleteMany.mockResolvedValue({ count: 0 });
});

describe("agent188 C1 createEventPbacProcedure team-delete gate", () => {
  it("foreign team delete: Org-A-only authed user proceeds through gate to real deleteHandler -> prisma.eventType.delete", async () => {
    hoisted.eventTypeFindUnique.mockResolvedValue(foreignTeamEvent);
    const procedure = createEventPbacProcedure("eventType.delete", [MembershipRole.ADMIN, MembershipRole.OWNER]);
    const mw = getMiddleware(procedure);
    let nextCalled = false;
    const next = async () => {
      nextCalled = true;
      const result = await deleteHandler({ ctx: { user: ATT }, input: { id: 9002 } });
      return { ctx: mockCtx, result };
    };

    await expect(mwCall(mw, { id: 9002 }, next)).resolves.not.toThrow();

    booleans.stub_returns_true = nextCalled;
    booleans.foreign_delete_reached_prisma = hoisted.eventTypeDelete.mock.calls.length > 0;
    expect(nextCalled).toBe(true);
    expect(hoisted.eventTypeCustomInputDeleteMany).toHaveBeenCalledWith({ where: { eventTypeId: 9002 } });
    expect(hoisted.eventTypeDelete).toHaveBeenCalledWith({ where: { id: 9002 } });
  });

  it("control personal own delete: owner passes gate and deleteHandler reaches prisma", async () => {
    hoisted.eventTypeFindUnique.mockResolvedValue({
      id: 9001,
      userId: 999,
      teamId: null,
      users: [{ id: 999 }],
      team: null,
    });
    const mw = getMiddleware(createEventPbacProcedure("eventType.delete", [MembershipRole.ADMIN, MembershipRole.OWNER]));
    const next = async () => {
      const result = await deleteHandler({ ctx: { user: ATT }, input: { id: 9001 } });
      return { ctx: mockCtx, result };
    };

    await expect(mwCall(mw, { id: 9001 }, next)).resolves.not.toThrow();
    booleans.personal_own_delete_reached_prisma = hoisted.eventTypeDelete.mock.calls.length > 0;
    expect(hoisted.eventTypeDelete).toHaveBeenCalledWith({ where: { id: 9001 } });
  });

  it("control personal foreign delete: non-owner is FORBIDDEN and prisma delete NOT called", async () => {
    hoisted.eventTypeFindUnique.mockResolvedValue({
      id: 9003,
      userId: 201,
      teamId: null,
      users: [{ id: 201 }],
      team: null,
    });
    const mw = getMiddleware(createEventPbacProcedure("eventType.delete", [MembershipRole.ADMIN, MembershipRole.OWNER]));
    let nextCalled = false;
    const next = async () => {
      nextCalled = true;
      return { ctx: mockCtx };
    };

    await expect(mwCall(mw, { id: 9003 }, next)).rejects.toThrow(TRPCError);
    booleans.personal_foreign_denied = !nextCalled && hoisted.eventTypeDelete.mock.calls.length === 0;
    expect(nextCalled).toBe(false);
    expect(hoisted.eventTypeDelete).not.toHaveBeenCalled();
  });

  it("contrast eventOwnerProcedure: foreign user denied (correct check exists but unused by delete router)", async () => {
    hoisted.eventTypeFindUnique.mockResolvedValue({
      id: 9002,
      userId: null,
      users: [] as { id: number }[],
      team: { members: [{ userId: 201, role: "ADMIN" }, { userId: 202, role: "OWNER" }] },
    });
    const mw = getMiddleware(eventOwnerProcedure);
    let nextCalled = false;
    const next = async () => {
      nextCalled = true;
      return { ctx: mockCtx };
    };

    await expect(mwCall(mw, { id: 9002, users: [] }, next)).rejects.toThrow(TRPCError);
    booleans.eventOwner_foreign_denied = !nextCalled;
    expect(nextCalled).toBe(false);
  });

  it("foreign update gate: eventType.update PBAC procedure also passes for foreign team member (gate only, heavy update handler not invoked)", async () => {
    hoisted.eventTypeFindUnique.mockResolvedValue(foreignTeamEvent);
    const mw = getMiddleware(createEventPbacProcedure("eventType.update", [MembershipRole.ADMIN, MembershipRole.OWNER]));
    let nextCalled = false;
    const next = async () => {
      nextCalled = true;
      return { ctx: mockCtx };
    };

    await expect(mwCall(mw, { id: 9002 }, next)).resolves.not.toThrow();
    booleans.foreign_update_gate_passed = nextCalled;
    expect(nextCalled).toBe(true);
  });
});
