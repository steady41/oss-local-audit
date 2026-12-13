// Stand-in for the generated '@documenso/prisma/generated/types' module
// (prisma-kysely output, not committed upstream). utils/teams.ts value-imports
// TeamMemberRole from there; the type TeamGroup is erased at transform time.
export const TeamMemberRole = { ADMIN: 'ADMIN', MANAGER: 'MANAGER', MEMBER: 'MEMBER' } as const;
export type TeamGroup = { teamRole: 'ADMIN' | 'MANAGER' | 'MEMBER' };
