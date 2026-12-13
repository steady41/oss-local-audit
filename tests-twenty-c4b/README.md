# agent217 TWENTY-C4B harness

Verifies agent162 §C4b at unit level against twentyhq/twenty@9eaf59b93b770d999bfb4e65e68791ef22ac349f.

- `agent217-twenty-c4b.spec.ts` is copied by CI into
  `packages/twenty-server/src/engine/metadata-modules/navigation-menu-item/services/__tests__/`
  in a fresh upstream checkout and run with the upstream jest config
  (`--silent=false`, booleans-only `AGENT217_RESULTS` log line).
- Real code exercised: `NavigationMenuItemService.findById/findAll/update/delete`,
  `NavigationMenuItemAccessService` (update/delete controls),
  `fromFlatNavigationMenuItemToNavigationMenuItemDto`.
- Mocked (not on tested paths / injected collaborators): flat-entity maps
  cache (returns victim favorite row for the workspace), application
  service, migration validate/build/run service, standard-map builder,
  record-identifier service, setting-permissions service.
- Boundary not executed: GraphQL resolver/guard layer. The attack call uses
  exactly the resolver's service-call shape
  (`findById({id, workspaceId})`, resolver :102-105); that signature has no
  `userWorkspaceId` parameter at all, while `findAll` filters user-scoped
  items to the caller (:79-91) and update/delete enforce ownership via
  `NavigationMenuItemAccessService`.
- Impact (LOW, explicit): same-workspace only; attacker must know the
  victim item UUID; disclosure is favorite-entry metadata only (name —
  the DTO field is `name`, agent162 said "label" generically — position,
  owner userWorkspaceId, target record id); no write, no cross-workspace.
- Install deviation: assignment said pnpm; upstream @9eaf59b is Yarn 4
  (see workflow header), CI follows upstream `ci-server.yaml`.
