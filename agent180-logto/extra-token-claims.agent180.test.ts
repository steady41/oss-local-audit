import { GrantType, type Scope } from '@logto/schemas';
import { type AccessToken, type KoaContextWithOIDC } from 'oidc-provider';

import { createUserLibrary } from '#src/libraries/user.js';
import { createOidcContext } from '#src/test-utils/oidc-provider.js';
import { MockQueries, MockTenant } from '#src/test-utils/tenant.js';

const { jest } = import.meta;

const { getExtraTokenClaimsForOrganizationApiResource } = await import('./extra-token-claims.js');

const accountId = 'user-attacker-1';
const organizationId = 'org-victim-1';
const resource = 'https://api.example.com';
const personalScope = { id: 'scope-personal', name: 'read:docs' };
const orgScope = { id: 'scope-org-only', name: 'org-only:read' };

const createAuthCodeToken = (ctx: KoaContextWithOIDC, clientId = 'app-first-party'): AccessToken =>
  Object.create(ctx.oidc.provider.AccessToken.prototype, {
    accountId: { value: accountId, enumerable: true },
    clientId: { value: clientId, enumerable: true },
    // Authorization-code context: the production claim builder is grant-agnostic
    // (it checks only token instance + params), so a membership check that lived
    // here for refresh/token-exchange would be visible by its absence.
    gty: { value: GrantType.AuthorizationCode, enumerable: true },
  }) as AccessToken;

const callClaimBuilder = async (isMember: boolean) => {
  const findApplicationById = jest.fn().mockResolvedValue({ isThirdParty: false });
  const tenant = new MockTenant(undefined, { applications: { findApplicationById } });
  // Membership lookup used by refresh/token-exchange (checkOrganizationAccess):
  // returns NOT member for the non-member case.
  const membershipExists = jest
    .spyOn(tenant.queries.organizations.relations.users, 'exists')
    .mockResolvedValue(isMember);
  const ctx = createOidcContext({
    params: { organization_id: organizationId, resource },
    client: { clientId: 'app-first-party' } as unknown as KoaContextWithOIDC['oidc']['client'],
  });

  const result = await getExtraTokenClaimsForOrganizationApiResource(
    ctx,
    createAuthCodeToken(ctx),
    { envSet: tenant.envSet, queries: tenant.queries }
  );

  return { result, membershipExists };
};

const findScopesForMembership = async (isMember: boolean) => {
  const getUserResourceScopes = jest
    .fn()
    .mockImplementation(async (_userId: string, _indicator: string, orgId?: string) => {
      // Faithful to queries/organization/user-role-relations.ts SQL: joins
      // OrganizationRoleUserRelations on userId (+ organizationId when given),
      // so a non-member (no role relation row) yields no org resource scopes.
      return orgId === organizationId && isMember ? [orgScope] : [];
    });
  const membershipExists = jest.fn().mockResolvedValue(isMember);

  const queries = new MockQueries({
    usersRoles: {
      findUsersRolesByUserId: jest.fn().mockResolvedValue([{ userId: accountId, roleId: 'role-personal' }]),
    },
    rolesScopes: {
      findRolesScopesByRoleIds: jest
        .fn()
        .mockResolvedValue([{ roleId: 'role-personal', scopeId: personalScope.id }]),
    },
    scopes: {
      findScopesByIdsAndResourceIndicator: jest
        .fn()
        .mockImplementation(async (scopeIds: string[]) =>
          [personalScope, orgScope]
            .filter(({ id }) => scopeIds.includes(id))
            // eslint-disable-next-line @typescript-eslint/consistent-type-assertions -- test double for Scope entity
            .map((scope) => scope as unknown as Scope)
        ),
    },
    organizations: {
      relations: {
        users: { exists: membershipExists },
        usersRoles: { getUserResourceScopes },
      },
    },
    // eslint-disable-next-line @typescript-eslint/consistent-type-assertions -- partial test double, nested relations replaced intentionally
  } as unknown as ConstructorParameters<typeof MockQueries>[0]);

  const { findUserScopesForResourceIndicator } = createUserLibrary('mock_id', queries);
  // oidc/init.ts first-party branch: findFromOrganizations=true with supplied organizationId
  const scopes = await findUserScopesForResourceIndicator(accountId, resource, true, organizationId);

  return { scopes, getUserResourceScopes, membershipExists };
};

describe('agent180 LOGTO C2 authorization_code org-context (unit)', () => {
  it('non-member: organization_id claim present despite membership lookup returning false', async () => {
    const { result, membershipExists } = await callClaimBuilder(false);
    const { scopes } = await findScopesForMembership(false);

    const orgClaimPresent = result?.organization_id === organizationId;
    const orgOnlyPresent = scopes.some(({ name }) => name === orgScope.name);
    const personalPresent = scopes.some(({ name }) => name === personalScope.name);

    // eslint-disable-next-line no-console -- boolean evidence lines for CI summary
    console.log(
      `AGENT180_ORG_CLAIM_PRESENT_NONMEMBER=${orgClaimPresent} AGENT180_ORG_SCOPES_PRESENT_NONMEMBER=${orgOnlyPresent} AGENT180_PERSONAL_SCOPE_PRESENT_NONMEMBER=${personalPresent} AGENT180_MEMBERSHIP_LOOKUP_CALLED_BY_CLAIM_BUILDER=${membershipExists.mock.calls.length > 0} AGENT180_NONMEMBER_SCOPES=${scopes.map(({ name }) => name).join(',')}`
    );

    expect(result).toEqual({ organization_id: organizationId });
    expect(orgClaimPresent).toBe(true);
    // SQL-backed org-role scope lookup yields nothing for a non-member; personal scopes remain.
    expect(orgOnlyPresent).toBe(false);
    expect(personalPresent).toBe(true);
    // The builder never consults membership at all (refresh path does, see control below).
    expect(membershipExists).not.toHaveBeenCalled();
  });

  it('member control: organization_id claim + org-only + personal scopes present', async () => {
    const { result } = await callClaimBuilder(true);
    const { scopes } = await findScopesForMembership(true);

    const orgClaimPresent = result?.organization_id === organizationId;
    const orgOnlyPresent = scopes.some(({ name }) => name === orgScope.name);
    const personalPresent = scopes.some(({ name }) => name === personalScope.name);
    const memberControl = orgClaimPresent && orgOnlyPresent && personalPresent;

    // eslint-disable-next-line no-console -- boolean evidence lines for CI summary
    console.log(
      `AGENT180_MEMBER_CONTROL=${memberControl} AGENT180_MEMBER_ORG_CLAIM_PRESENT=${orgClaimPresent} AGENT180_MEMBER_ORG_SCOPES_PRESENT=${orgOnlyPresent} AGENT180_MEMBER_SCOPES=${scopes.map(({ name }) => name).join(',')}`
    );

    expect(memberControl).toBe(true);
  });
});
