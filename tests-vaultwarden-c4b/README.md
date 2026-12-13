# Agent222 VAULTWARDEN-C4B-VERIFY

Local OSS unit verification of agent212 §C4b against
`dani-garcia/vaultwarden@37b3da1b2c76fc2ff3dbe6b56cc776b51e408f77`.

- `agent222.patch` — adds one `#[cfg(sqlite)] #[test]`
  `agent222_c4b_self_grant_via_edit_member` at the end of the
  `src/api/core/organizations.rs` `mod tests` (adapted from the upstream
  `:4253 check_member_grants_tests` / `test_db` patterns: sqlite in-memory via
  `test_db::run`, `test_db::custom_member(ManageUsers)`,
  `test_db::collection`, `Group::new(access_all=true)`).

The test goes one step further than :4253: it calls the real `edit_member`
handler (`PUT /organizations/<org>/users/<member>`) as a Custom+ManageUsers-only
confirmed member editing **self**, with
`collections=[{id:C, read_only:false, hide_passwords:false, manage:true}]`
and `groups=[access_all group]`, `type:4`, `permissions:{manageUsers:true}`.
It then queries the DB (`CollectionUser::find_by_user`,
`GroupUser::find_by_member`, `Collection::can_access_collection`,
`is_coll_manageable_by_user`) and prints/writes one line:

```
AGENT222_RESULTS before_access=.. before_cu=.. before_group=.. self_accepted=.. self_cu_manage=.. self_group_join=.. can_access_after=.. manageable_after=.. actor_still_manageusers=.. actor_access_all=.. other_accepted=.. other_cu_manage=.. plain_guard_denied=.. actor_has_managegroups=.. actor_editany=..
```

Controls:
- OTHER: same actor edits another plain User member with the same payload.
  Code (`check_role_manageable`: Custom may manage User/Custom) predicts
  ACCEPTED — that is ManageUsers' intended function. Recorded as boolean and
  asserted only as harness sanity; the spawner note expecting denial
  contradicts :4253/`check_role_manageable` and is not forced.
- Plain User: computed from the `ManageUsersHeaders` guard predicate
  (`auth.rs permission_headers!`: confirmed Admin/Owner OR
  `has_custom_permission(ManageUsers)`) — plain User has neither, so the
  Rocket guard denies before `edit_member` runs. Boolean `plain_guard_denied`.

Caveat (must appear in verdict): upstream test :4253 already pins
`check_member_grants` returning Ok for actor=self with a same-org
`manage:true` collection and an `access_all` group, i.e. the acceptance may
be upstream by-design (ManageUsers assigning collections may be intended,
including to self). A confirmed-unit result proves the code path persists
the grant; it does not by itself settle the by-design dispute.

CI: `.github/workflows/agent222-vaultwarden.yml` (workflow_dispatch,
max 2 iterations per assignment). No prod, no secrets.
