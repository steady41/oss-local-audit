// Stand-in for '@documenso/prisma' (the real module constructs a PrismaClient).
// The test installs implementations on team.findFirst / envelope.findFirst that
// emulate the Prisma where-semantics the upstream code builds, so this stub
// itself contains no authorization logic.
import { vi } from 'vitest';

export const prisma = {
  team: { findFirst: vi.fn() },
  envelope: { findFirst: vi.fn() },
};
