// Copyright 2026 Agent104 (local OSS audit harness, not upstream).
// SPDX-License-Identifier: MIT
//
// Integration proof: HTTP signature made with attacker key (person 30)
// but Follow body actor claims victim (person 15). Logs AGENT104_*
// verdict booleans; passes if the request was processed
// deterministically either way (accepted+row => binding missing,
// rejected+no row => binding present). Keys are generated in-process
// by the mock; private keys are never logged.

package integration

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"testing"
	"time"

	"forgejo.org/models/unittest"
	user_model "forgejo.org/models/user"
	"forgejo.org/modules/activitypub"
	"forgejo.org/modules/setting"
	"forgejo.org/modules/test"
	"forgejo.org/routers"
	"forgejo.org/services/contexttest"
	"forgejo.org/services/federation"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func a104Fingerprint(pub string) string {
	sum := sha256.Sum256([]byte(pub))
	return hex.EncodeToString(sum[:8])
}

func a104VictimFollower(t *testing.T, localUserID int64) (federatedCreated bool, followerRow bool) {
	t.Helper()
	victim := &user_model.FederatedUser{ExternalID: "15"}
	var err error
	federatedCreated, err = unittest.LoadBeanIfExists(victim)
	require.NoError(t, err)
	if !federatedCreated {
		return false, false
	}
	followerRow = unittest.BeanExists(t, &user_model.FederatedUserFollower{
		FollowedUserID:  localUserID,
		FollowingUserID: victim.UserID,
	})
	return true, followerRow
}

func TestActivityPubSignerMismatch(t *testing.T) {
	defer test.MockVariableValue(&setting.Federation.Enabled, true)()
	defer test.MockVariableValue(&setting.Federation.SignatureEnforced, true)()
	defer test.MockVariableValue(&setting.Federation.InsecureAllowInvalidHosts, true)()
	defer test.MockVariableValue(&testWebRoutes, routers.NormalRoutes())()

	require.NoError(t, federation.Init())

	mock := test.NewFederationServerMock()
	require.GreaterOrEqual(t, len(mock.Persons), 2)
	victim := mock.Persons[0]   // id 15
	attacker := mock.Persons[1] // id 30
	federatedSrv := mock.DistantServer(t)
	defer federatedSrv.Close()

	t.Logf("AGENT104_VICTIM_PUBKEY_FP=%s", a104Fingerprint(victim.PubKey))
	t.Logf("AGENT104_ATTACKER_PUBKEY_FP=%s", a104Fingerprint(attacker.PubKey))

	onApplicationRun(t, func(t *testing.T, localUrl *url.URL) {
		defer test.MockVariableValue(&setting.AppURL, localUrl.String())()

		distantURL := federatedSrv.URL
		victimAliasURL := fmt.Sprintf("%s/api/v1/activitypub/user-id/alias%v", distantURL, victim.ID)
		localUser := unittest.AssertExistsAndLoadBean(t, &user_model.User{ID: 2})
		localUser2URL := localUrl.JoinPath("/api/v1/activitypub/user-id/2").String()
		localUser2Inbox := localUrl.JoinPath("/api/v1/activitypub/user-id/2/inbox").String()

		ctx, _ := contexttest.MockAPIContext(t, localUser2Inbox)

		// Precondition: no victim follower row yet.
		preCreated, preRow := a104VictimFollower(t, localUser.ID)
		t.Logf("AGENT104_PRE_VICTIM_FEDERATED_CREATED=%v PRE_VICTIM_FOLLOWER_ROW=%v", preCreated, preRow)
		assert.False(t, preRow)

		cf, err := activitypub.NewClientFactoryWithTimeout(60 * time.Second)
		require.NoError(t, err)

		distantURI, err := url.Parse(distantURL)
		require.NoError(t, err)

		// --- MISMATCH: signed by attacker (30), body actor = victim (15 alias) ---
		mismatchBody := fmt.Appendf(nil,
			`{"type":"Follow",`+
				`"actor":"%s",`+
				`"object":"%s"}`,
			victimAliasURL,
			localUser2URL,
		)
		ac, err := cf.WithKeysDirect(ctx, attacker.PrivKey, attacker.KeyID(federatedSrv.URL), []*url.URL{distantURI})
		require.NoError(t, err)

		resp, err := ac.Post(mismatchBody, localUser2Inbox)
		require.NoError(t, err)
		statusMismatch := resp.StatusCode
		if resp.Body != nil {
			_, _ = io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
		}
		fedCreated, rowAfterMismatch := a104VictimFollower(t, localUser.ID)
		bugConfirmed := (statusMismatch == http.StatusAccepted || statusMismatch == http.StatusNoContent) && rowAfterMismatch
		t.Logf("AGENT104_MISMATCH_STATUS=%d", statusMismatch)
		t.Logf("AGENT104_MISMATCH_VICTIM_FEDERATED_CREATED=%v", fedCreated)
		t.Logf("AGENT104_MISMATCH_VICTIM_FOLLOWER_ROW=%v", rowAfterMismatch)
		t.Logf("AGENT104_BUG_CONFIRMED_MISMATCH_ACCEPTED=%v", bugConfirmed)
		if fedCreated {
			t.Logf("AGENT104_MOCK_LASTPOST_HAS_ACCEPT=%v", len(mock.LastPost) > 0)
		}

		// --- CONTROL: signed by victim itself, body actor = victim ---
		controlBody := fmt.Appendf(nil,
			`{"type":"Follow",`+
				`"actor":"%s",`+
				`"object":"%s"}`,
			victimAliasURL,
			localUser2URL,
		)
		vc, err := cf.WithKeysDirect(ctx, victim.PrivKey, victim.KeyID(federatedSrv.URL), []*url.URL{distantURI})
		require.NoError(t, err)

		resp2, err := vc.Post(controlBody, localUser2Inbox)
		require.NoError(t, err)
		statusControl := resp2.StatusCode
		if resp2.Body != nil {
			_, _ = io.Copy(io.Discard, resp2.Body)
			resp2.Body.Close()
		}
		_, rowAfterControl := a104VictimFollower(t, localUser.ID)
		t.Logf("AGENT104_CONTROL_STATUS=%d", statusControl)
		t.Logf("AGENT104_CONTROL_VICTIM_FOLLOWER_ROW=%v", rowAfterControl)
		t.Logf("AGENT104_CONTROL_SIGNING_WORKS=%v", statusControl == http.StatusAccepted || statusControl == http.StatusNoContent)

		// Well-formed deterministic outcome either way; verdict is in markers above.
		assert.Contains(t, []int{http.StatusAccepted, http.StatusNoContent, http.StatusBadRequest, http.StatusForbidden}, statusMismatch)
		assert.Contains(t, []int{http.StatusAccepted, http.StatusNoContent}, statusControl)
	})
}
