package acl

import (
	"slices"
	"testing"

	"github.com/stretchr/testify/assert"

	authpublic "github.com/OliveTin/OliveTin/internal/auth/authpublic"
	config "github.com/OliveTin/OliveTin/internal/config"
)

// Agent186: verify agent181 C1 (cross-provider username collision).
//
// Replication note: the real OAuth2 constructor is unexported
// (lookupOAuth2UserBySession, restapi_auth_oauth2.go:636-641) and its
// session store has no exported setter, so it cannot be called from
// package acl. The OAuth2 user below replicates its fields exactly:
// Username=session.Username (GitHub "login" field,
// restapi_auth_oauth2_providers.go:17, stored at session creation
// restapi_auth_oauth2.go:420-424), UsergroupLine=session.Usergroup
// ("" for GitHub: no UserGroupField set, restapi_auth_oauth2.go:536),
// Provider="oauth2" hardcoded (stored providerName discarded),
// SID=sessionID (dummy value; SID is not used by ACL matching).
func TestAgent186OliveTinC1CrossProviderCollision(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.DefaultPermissions = config.PermissionsList{View: false, Exec: false, Logs: false, Kill: false}
	cfg.AccessControlLists = []*config.AccessControlList{
		{
			Name:             "alice-admin",
			MatchUsernames:   []string{"alice"},
			AddToEveryAction: true,
			Permissions:      config.PermissionsList{View: true, Exec: true, Logs: true, Kill: true},
		},
	}
	cfg.Sanitize()

	action := &config.Action{ID: "agent186_test_action", Title: "Agent186 Test Action"}

	oauthAlice := &authpublic.AuthenticatedUser{
		Username:      "alice",
		UsergroupLine: "",
		Provider:      "oauth2",
		SID:           "agent186-dummy-session-id",
	}
	oauthAlice.BuildUserAcls(cfg)

	oauthBob := &authpublic.AuthenticatedUser{
		Username:      "bob",
		UsergroupLine: "",
		Provider:      "oauth2",
		SID:           "agent186-dummy-session-id-bob",
	}
	oauthBob.BuildUserAcls(cfg)

	localAlice := &authpublic.AuthenticatedUser{
		Username:      "alice",
		UsergroupLine: "admins",
		Provider:      "local",
	}
	localAlice.BuildUserAcls(cfg)

	oauthAliceAcl := slices.Contains(oauthAlice.Acls, "alice-admin")
	oauthAliceExec := IsAllowedExec(cfg, oauthAlice, action)
	oauthBobAcl := slices.Contains(oauthBob.Acls, "alice-admin")
	oauthBobExec := IsAllowedExec(cfg, oauthBob, action)
	localAliceAcl := slices.Contains(localAlice.Acls, "alice-admin")
	localAliceExec := IsAllowedExec(cfg, localAlice, action)
	defaultPermsFalse := !cfg.DefaultPermissions.View && !cfg.DefaultPermissions.Exec &&
		!cfg.DefaultPermissions.Logs && !cfg.DefaultPermissions.Kill

	t.Logf("AGENT186_RESULTS oauth_alice_acl=%v oauth_alice_exec=%v oauth_bob_acl=%v oauth_bob_exec=%v local_alice_acl=%v local_alice_exec=%v oauth_alice_provider_oauth2=%v oauth_alice_provider_not_github=%v default_perms_false=%v",
		oauthAliceAcl, oauthAliceExec, oauthBobAcl, oauthBobExec,
		localAliceAcl, localAliceExec,
		oauthAlice.Provider == "oauth2", oauthAlice.Provider != "github",
		defaultPermsFalse)

	assert.True(t, defaultPermsFalse, "defaultPermissions must all be false")
	assert.True(t, oauthAliceAcl, "C1: OAuth2 alice Acls must contain alice-admin (collision)")
	assert.True(t, oauthAliceExec, "C1: OAuth2 alice must be allowed exec (collision)")
	assert.False(t, oauthBobAcl, "control: OAuth2 bob must not match alice-admin")
	assert.False(t, oauthBobExec, "control: OAuth2 bob must not be allowed exec")
	assert.True(t, localAliceAcl, "sanity: local alice must match alice-admin (legit)")
	assert.True(t, localAliceExec, "sanity: local alice must be allowed exec (legit)")
}
