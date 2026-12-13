// agent217 TWENTY-C4b verify (agent162 §C4b), unit level against verbatim
// twentyhq/twenty@9eaf59b NavigationMenuItemService.
// Boundary (labelled): GraphQL resolver/guard layer NOT executed. Tested
// call is exactly the resolver's service call shape (resolver :102-105:
// findById({ id, workspaceId: workspace.id }) -- no userWorkspaceId exists
// in that signature), with the flat-entity cache mocked (the "workspace
// repository" analogue: it returns the victim favorite row for the
// workspace). Heavy collaborators not on the tested paths (migration
// builder, application service, standard-map builder, record-identifier)
// are module-mocked; NavigationMenuItemAccessService (update/delete
// ownership control) and the DTO conversion are REAL.
// Fixture marker ZZMARKER217 lives only in the fixture name field.
// Prints booleans only (AGENT217_RESULTS line). Impact framing: LOW --
// same-workspace, UUID required, metadata-only read of a favorite entry.

jest.mock('src/engine/core-modules/application/application.service', () => ({
  ApplicationService: class ApplicationService {},
}));
jest.mock(
  'src/engine/metadata-modules/flat-entity/services/workspace-many-or-all-flat-entity-maps-cache.service',
  () => ({
    WorkspaceManyOrAllFlatEntityMapsCacheService:
      class WorkspaceManyOrAllFlatEntityMapsCacheService {},
  }),
);
jest.mock(
  'src/engine/workspace-manager/workspace-migration/services/workspace-migration-validate-build-and-run-service',
  () => ({
    WorkspaceMigrationValidateBuildAndRunService:
      class WorkspaceMigrationValidateBuildAndRunService {},
  }),
);
jest.mock(
  'src/engine/workspace-manager/twenty-standard-application/utils/navigation-menu-item/build-standard-flat-navigation-menu-item-maps.util',
  () => ({
    buildStandardFlatNavigationMenuItemMaps: () => ({}),
  }),
);
jest.mock(
  'src/engine/metadata-modules/navigation-menu-item/services/navigation-menu-item-record-identifier.service',
  () => ({
    NavigationMenuItemRecordIdentifierService:
      class NavigationMenuItemRecordIdentifierService {},
  }),
);
jest.mock('src/engine/permissions/setting-permissions.service', () => ({
  SettingPermissionsService: class SettingPermissionsService {},
}));
// Flat utils not executed on tested paths: update/delete throw in the
// (real) access service before fromUpdate/computeRemoval are reached;
// create/home-reset utils are never called here. findById/findAll use the
// real fromFlatNavigationMenuItemToNavigationMenuItemDto; delete uses the
// real fromDelete...OrThrow lookup before the access check.
jest.mock(
  'src/engine/metadata-modules/flat-navigation-menu-item/utils/add-flat-navigation-menu-item-to-maps-and-update-index.util',
  () => ({ addFlatNavigationMenuItemToMapsAndUpdateIndex: () => {} }),
);
jest.mock(
  'src/engine/metadata-modules/flat-navigation-menu-item/utils/compute-navigation-menu-home-reset-operations.util',
  () => ({
    computeNavigationMenuHomeResetOperations: () => ({
      flatEntityToDelete: [],
      flatEntityToUpdate: [],
    }),
  }),
);
jest.mock(
  'src/engine/metadata-modules/flat-navigation-menu-item/utils/compute-navigation-menu-item-removal-operations.util',
  () => ({
    computeNavigationMenuItemRemovalOperations: () => ({
      flatEntityToDelete: [],
      flatEntityToUpdate: [],
    }),
  }),
);
jest.mock(
  'src/engine/metadata-modules/flat-navigation-menu-item/utils/from-create-navigation-menu-item-input-to-flat-navigation-menu-item-to-create.util',
  () => ({
    fromCreateNavigationMenuItemInputToFlatNavigationMenuItemToCreate: () => ({}),
  }),
);
jest.mock(
  'src/engine/metadata-modules/flat-navigation-menu-item/utils/from-update-navigation-menu-item-input-to-flat-navigation-menu-item-to-update-or-throw.util',
  () => ({
    fromUpdateNavigationMenuItemInputToFlatNavigationMenuItemToUpdateOrThrow:
      () => ({}),
  }),
);
jest.mock(
  'src/engine/workspace-manager/workspace-migration/exceptions/workspace-migration-builder-exception',
  () => ({
    WorkspaceMigrationBuilderException: class WorkspaceMigrationBuilderException extends Error {},
  }),
);

import { NavigationMenuItemType } from 'src/engine/metadata-modules/navigation-menu-item/enums/navigation-menu-item-type.enum';
import { type FlatNavigationMenuItem } from 'src/engine/metadata-modules/flat-navigation-menu-item/types/flat-navigation-menu-item.type';
import { type FlatNavigationMenuItemMaps } from 'src/engine/metadata-modules/flat-navigation-menu-item/types/flat-navigation-menu-item-maps.type';
import { NavigationMenuItemService } from 'src/engine/metadata-modules/navigation-menu-item/navigation-menu-item.service';
import { NavigationMenuItemAccessService } from 'src/engine/metadata-modules/navigation-menu-item/services/navigation-menu-item-access.service';
import { NavigationMenuItemExceptionCode } from 'src/engine/metadata-modules/navigation-menu-item/navigation-menu-item.exception';

const WORKSPACE_ID = '00000000-0000-4000-8000-0000000000a1';
const VICTIM_USER_WORKSPACE_ID = '00000000-0000-4000-8000-0000000000b1';
const ATTACKER_USER_WORKSPACE_ID = '00000000-0000-4000-8000-0000000000c1';
const VICTIM_ITEM_ID = '00000000-0000-4000-8000-0000000000d1';
const ATTACKER_ITEM_ID = '00000000-0000-4000-8000-0000000000e1';
const WORKSPACE_ITEM_ID = '00000000-0000-4000-8000-0000000000f1';
const VICTIM_TARGET_RECORD_ID = '00000000-0000-4000-8000-000000000011';
const CUSTOM_APPLICATION_UNIVERSAL_IDENTIFIER = 'custom-application';
const NOW = '2026-11-19T00:00:00.000Z';

// Adapted from upstream compute-navigation-menu-item-removal-operations.util.spec.ts
// buildFlatNavigationMenuItem fixture pattern.
const buildFlatNavigationMenuItem = (
  properties: Partial<FlatNavigationMenuItem> & { id: string },
): FlatNavigationMenuItem => ({
  type: NavigationMenuItemType.LINK,
  universalIdentifier: `${properties.id}-universal-identifier`,
  applicationId: CUSTOM_APPLICATION_UNIVERSAL_IDENTIFIER,
  applicationUniversalIdentifier: CUSTOM_APPLICATION_UNIVERSAL_IDENTIFIER,
  workspaceId: WORKSPACE_ID,
  userWorkspaceId: null,
  targetRecordId: null,
  targetObjectMetadataId: null,
  targetObjectMetadataUniversalIdentifier: null,
  viewId: null,
  viewUniversalIdentifier: null,
  parentId: null,
  parentUniversalIdentifier: null,
  pageLayoutId: null,
  pageLayoutUniversalIdentifier: null,
  agentChatChannelId: null,
  agentChatChannelUniversalIdentifier: null,
  workflowId: null,
  workflowUniversalIdentifier: null,
  agentId: null,
  agentUniversalIdentifier: null,
  name: null,
  link: null,
  nativePageKey: null,
  builtInSectionKey: null,
  visibleItemLimit: null,
  conditionalAvailability: null,
  icon: null,
  color: null,
  position: 0,
  isActive: true,
  overrides: null,
  createdAt: NOW,
  updatedAt: NOW,
  ...properties,
});

const victimFavorite = buildFlatNavigationMenuItem({
  id: VICTIM_ITEM_ID,
  userWorkspaceId: VICTIM_USER_WORKSPACE_ID,
  name: 'ZZMARKER217',
  link: 'https://example.invalid/victim-favorite',
  position: 42,
  targetRecordId: VICTIM_TARGET_RECORD_ID,
});

const attackerFavorite = buildFlatNavigationMenuItem({
  id: ATTACKER_ITEM_ID,
  userWorkspaceId: ATTACKER_USER_WORKSPACE_ID,
  name: 'attacker-own-fixture',
  position: 1,
});

const workspaceItem = buildFlatNavigationMenuItem({
  id: WORKSPACE_ITEM_ID,
  userWorkspaceId: null,
  name: 'workspace-fixture',
  position: 2,
});

const buildMaps = (
  items: FlatNavigationMenuItem[],
): FlatNavigationMenuItemMaps => ({
  byUniversalIdentifier: Object.fromEntries(
    items.map((item) => [item.universalIdentifier, item]),
  ),
  universalIdentifierById: Object.fromEntries(
    items.map((item) => [item.id, item.universalIdentifier]),
  ),
  universalIdentifiersByApplicationId: {},
  byUserWorkspaceIdAndParentId: {},
});

const flatNavigationMenuItemMaps = buildMaps([
  victimFavorite,
  attackerFavorite,
  workspaceItem,
]);

const emptyFlatPageLayoutMaps = {
  byUniversalIdentifier: {},
  universalIdentifierById: {},
  universalIdentifiersByApplicationId: {},
};

const cacheServiceMock = {
  getOrRecomputeManyOrAllFlatEntityMaps: jest.fn(async () => ({
    flatNavigationMenuItemMaps,
    flatPageLayoutMaps: emptyFlatPageLayoutMaps,
  })),
};

const applicationServiceMock = {
  findWorkspaceTwentyStandardAndCustomApplicationOrThrow: jest.fn(
    async () => ({
      workspaceCustomFlatApplication: {
        id: 'custom-application-internal-id',
        universalIdentifier: CUSTOM_APPLICATION_UNIVERSAL_IDENTIFIER,
      },
      twentyStandardFlatApplication: {
        id: 'standard-application-internal-id',
        universalIdentifier: 'standard-application',
      },
    }),
  ),
};

const settingPermissionsServiceMock = {
  hasPermissionFlag: jest.fn(async () => false),
};

const buildService = () =>
  new NavigationMenuItemService(
    {} as never,
    cacheServiceMock as never,
    applicationServiceMock as never,
    new NavigationMenuItemAccessService(
      settingPermissionsServiceMock as never,
    ),
    {} as never,
  );

const attemptCode = async (attempt: () => Promise<unknown>): Promise<string> => {
  try {
    await attempt();
    return 'NO_THROW';
  } catch (error) {
    return (error as { code?: string })?.code ?? 'THREW_WITHOUT_CODE';
  }
};

describe('agent217 twenty C4b navigation-menu-item findById', () => {
  it('attacker (no userWorkspaceId in findById) reads victim favorite; findAll/update/delete controls enforce ownership', async () => {
    const service = buildService();

    // Attack: exact resolver service-call shape (resolver :102-105).
    const byId = await service.findById({
      id: VICTIM_ITEM_ID,
      workspaceId: WORKSPACE_ID,
    });

    // Control 1: findAll for attacker excludes victim, includes own+workspace.
    const list = await service.findAll({
      workspaceId: WORKSPACE_ID,
      userWorkspaceId: ATTACKER_USER_WORKSPACE_ID,
    });
    const listIds = list.map((item) => item.id);

    // Control 2: update victim favorite denied by real access service.
    const updateCode = await attemptCode(() =>
      service.update({
        input: { id: VICTIM_ITEM_ID, name: 'ZZMARKER217-attempt' },
        workspaceId: WORKSPACE_ID,
        authUserWorkspaceId: ATTACKER_USER_WORKSPACE_ID,
      }),
    );

    // Control 3: delete victim favorite denied by real access service.
    const deleteCode = await attemptCode(() =>
      service.delete({
        id: VICTIM_ITEM_ID,
        workspaceId: WORKSPACE_ID,
        authUserWorkspaceId: ATTACKER_USER_WORKSPACE_ID,
      }),
    );

    const victimReturnedById =
      byId !== null && byId.id === VICTIM_ITEM_ID;
    const victimNameIsMarker = byId?.name === 'ZZMARKER217';
    const victimPositionPresent = byId?.position === 42;
    const victimOwnerIsVictim =
      byId?.userWorkspaceId === VICTIM_USER_WORKSPACE_ID;
    const victimTargetPresent =
      byId?.targetRecordId === VICTIM_TARGET_RECORD_ID;
    const findAllExcludesVictim = !listIds.includes(VICTIM_ITEM_ID);
    const findAllIncludesAttackerOwn = listIds.includes(ATTACKER_ITEM_ID);
    const updateVictimDenied =
      updateCode ===
      NavigationMenuItemExceptionCode.INVALID_NAVIGATION_MENU_ITEM_INPUT;
    const deleteVictimDenied =
      deleteCode ===
      NavigationMenuItemExceptionCode.INVALID_NAVIGATION_MENU_ITEM_INPUT;
    const secure = !victimReturnedById;

    // Booleans only -- no fixture/host values printed.
    console.log(
      [
        'AGENT217_RESULTS',
        `victim_favorite_returned_by_id=${victimReturnedById}`,
        `victim_name_is_marker=${victimNameIsMarker}`,
        `victim_position_present=${victimPositionPresent}`,
        `victim_owner_is_victim=${victimOwnerIsVictim}`,
        `victim_target_present=${victimTargetPresent}`,
        `findall_excludes_victim=${findAllExcludesVictim}`,
        `findall_includes_attacker_own=${findAllIncludesAttackerOwn}`,
        `update_victim_denied=${updateVictimDenied}`,
        `delete_victim_denied=${deleteVictimDenied}`,
        `secure=${secure}`,
      ].join(' '),
    );

    expect(victimReturnedById).toBe(true);
    expect(victimNameIsMarker).toBe(true);
    expect(victimPositionPresent).toBe(true);
    expect(victimOwnerIsVictim).toBe(true);
    expect(victimTargetPresent).toBe(true);
    expect(findAllExcludesVictim).toBe(true);
    expect(findAllIncludesAttackerOwn).toBe(true);
    expect(updateVictimDenied).toBe(true);
    expect(deleteVictimDenied).toBe(true);
  });
});
