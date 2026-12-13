// Values copied from upstream packages/prisma/schema.prisma @ d95266f (enum bodies).
// Only the enums referenced (by value) by the copied upstream files are provided.
export const TeamMemberRole = { ADMIN: 'ADMIN', MANAGER: 'MANAGER', MEMBER: 'MEMBER' } as const;
export const DocumentVisibility = {
  EVERYONE: 'EVERYONE',
  MANAGER_AND_ABOVE: 'MANAGER_AND_ABOVE',
  ADMIN: 'ADMIN',
} as const;
export const OrganisationGroupType = {
  INTERNAL_ORGANISATION: 'INTERNAL_ORGANISATION',
  INTERNAL_TEAM: 'INTERNAL_TEAM',
  CUSTOM: 'CUSTOM',
} as const;
export const EnvelopeType = { DOCUMENT: 'DOCUMENT', TEMPLATE: 'TEMPLATE' } as const;
export const DocumentStatus = {
  DRAFT: 'DRAFT',
  PENDING: 'PENDING',
  COMPLETED: 'COMPLETED',
  REJECTED: 'REJECTED',
  CANCELLED: 'CANCELLED',
} as const;
export const RecipientRole = {
  CC: 'CC',
  SIGNER: 'SIGNER',
  VIEWER: 'VIEWER',
  APPROVER: 'APPROVER',
  ASSISTANT: 'ASSISTANT',
} as const;
export const SendStatus = { NOT_SENT: 'NOT_SENT', SENT: 'SENT' } as const;
export const SigningStatus = { NOT_SIGNED: 'NOT_SIGNED', SIGNED: 'SIGNED', REJECTED: 'REJECTED' } as const;
export const ReadStatus = { NOT_OPENED: 'NOT_OPENED', OPENED: 'OPENED' } as const;
export const Prisma = { QueryMode: { insensitive: 'insensitive' } } as const;
