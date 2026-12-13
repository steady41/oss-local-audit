// Stand-in for '@documenso/prisma' (the real module constructs a PrismaClient).
// The test installs implementations on recipient.findMany /
// organisationMember.findMany that emulate the Prisma where-semantics the
// upstream code builds, so this stub itself contains no authorization logic.
import { vi } from 'vitest';

export const prisma = {
  recipient: { findMany: vi.fn() },
  organisationMember: { findMany: vi.fn() },
};
