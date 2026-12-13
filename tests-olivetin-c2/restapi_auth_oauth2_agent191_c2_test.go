package otoauth2

import (
	"slices"
	"testing"

	"github.com/OliveTin/OliveTin/internal/acl"
	authTypes "github.com/OliveTin/OliveTin/internal/auth/authpublic"
	config "github.com/OliveTin/OliveTin/internal/config"
	"github.com/stretchr/testify/assert"
)

// Agent191: verify agent181 C2 (group-separator injection via IdP groups).
//
// Real path, in-package (existing otoauth2 tests are package otoauth2):
// getUserInfo calls getGroupField(userData, provider.UserGroupField,
// cfg.AuthHttpHeaderUserGroupSep) (restapi_auth_oauth2.go:536), which for
// an array calls joinGroupArray (578-621): strings.Join(groups, sep),
// sep defaulting to " " when "" (616-618). The joined line is stored as
// the session Usergroup and later becomes UsergroupLine
// (lookupOAuth2UserBySession 636-641). BuildUserAcls -> matchesAcl ->
// MatchesUsergroupAcl -> parseUsergroupLine (authenticateduser.go:48-79,
// 97,105-107) re-splits on cfg.AuthHttpHeaderUserGroupSep; when sep is ""
// (the DefaultConfig default: config.go:348-401 sets no separator) it uses
// strings.Fields (authenticateduser.go:59-60). A single IdP group element
// "x admins" therefore round-trips to groups ["x", "admins"].
//
// Caveat: this requires an IdP that permits user-controlled/self-service
// group names containing the separator (here, a space).
func TestAgent191OliveTinC2GroupSeparatorInjection(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.DefaultPermissions = config.PermissionsList{View: false, Exec: false, Logs: false, Kill: false}
	cfg.AccessControlLists = []*config.AccessControlList{
		{
			Name:             "admins-admin",
			MatchUsergroups:  []string{"admins"},
			AddToEveryAction: true,
			Permissions:      config.PermissionsList{View: true, Exec: true, Logs: true, Kill: true},
		},
	}
	cfg.Sanitize()

	action := &config.Action{ID: "agent191_test_action", Title: "Agent191 Test Action"}

	makeUser := func(username string, groups []any) *authTypes.AuthenticatedUser {
		data := map[string]any{"groups": groups}
		line := getGroupField(data, "groups", cfg.AuthHttpHeaderUserGroupSep)
		user := &authTypes.AuthenticatedUser{
			Username:      username,
			UsergroupLine: line,
			Provider:      "oauth2",
			SID:           "agent191-dummy-session-" + username,
		}
		user.BuildUserAcls(cfg)
		return user
	}

	attacker := makeUser("mallory", []any{"x admins"})
	legit := makeUser("alice", []any{"users", "admins"})
	negative := makeUser("bob", []any{"xadmins"})

	sep := cfg.AuthHttpHeaderUserGroupSep
	attackerContainsAdmins := attacker.MatchesUsergroupAcl([]string{"admins"}, sep)
	attackerContainsX := attacker.MatchesUsergroupAcl([]string{"x"}, sep)
	attackerAcl := slices.Contains(attacker.Acls, "admins-admin")
	attackerExec := acl.IsAllowedExec(cfg, attacker, action)

	legitContainsAdmins := legit.MatchesUsergroupAcl([]string{"admins"}, sep)
	legitAcl := slices.Contains(legit.Acls, "admins-admin")
	legitExec := acl.IsAllowedExec(cfg, legit, action)

	negativeContainsAdmins := negative.MatchesUsergroupAcl([]string{"admins"}, sep)
	negativeAcl := slices.Contains(negative.Acls, "admins-admin")
	negativeExec := acl.IsAllowedExec(cfg, negative, action)

	defaultPermsFalse := !cfg.DefaultPermissions.View && !cfg.DefaultPermissions.Exec &&
		!cfg.DefaultPermissions.Logs && !cfg.DefaultPermissions.Kill

	t.Logf("AGENT191_RESULTS groups_after_roundtrip_contains_admins=%v exec_allowed=%v attacker_contains_x=%v attacker_acl=%v legit_contains_admins=%v legit_acl=%v legit_exec=%v negative_contains_admins=%v negative_acl=%v negative_exec=%v sep_empty=%v attacker_line_x_admins=%v default_perms_false=%v",
		attackerContainsAdmins, attackerExec, attackerContainsX, attackerAcl,
		legitContainsAdmins, legitAcl, legitExec,
		negativeContainsAdmins, negativeAcl, negativeExec,
		sep == "", attacker.UsergroupLine == "x admins", defaultPermsFalse)

	assert.True(t, defaultPermsFalse, "defaultPermissions must all be false")
	assert.True(t, sep == "", "default separator from DefaultConfig must be empty")
	assert.True(t, attacker.UsergroupLine == "x admins", "joined line must be the raw IdP group element")
	assert.True(t, attackerContainsAdmins, "C2: groups after roundtrip must contain admins")
	assert.True(t, attackerContainsX, "C2: groups after roundtrip must also contain x")
	assert.True(t, attackerAcl, "C2: attacker Acls must contain admins-admin")
	assert.True(t, attackerExec, "C2: attacker must be allowed exec on admins-only action")
	assert.True(t, legitContainsAdmins, "control: legit admins member must contain admins")
	assert.True(t, legitAcl, "control: legit admins member must match admins-admin")
	assert.True(t, legitExec, "control: legit admins member must be allowed exec")
	assert.False(t, negativeContainsAdmins, "control: xadmins must not contain admins")
	assert.False(t, negativeAcl, "control: xadmins must not match admins-admin")
	assert.False(t, negativeExec, "control: xadmins must not be allowed exec")
}
