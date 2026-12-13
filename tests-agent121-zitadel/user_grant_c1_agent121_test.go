package command

// Agent121 C1 verification test (local OSS audit, zitadel/zitadel@04f8441).
//
// Hypothesis: AddUserGrant checks permission on the grant org/project but
// never compares the target user's resource owner to the grant org, so a
// foreign-org user (orgC) can receive a role via a project granted to orgA.
//
// Cases per path (improved + old):
//   - foreign:   target user org = orgC, grant org/resourceOwner = orgA (project
//                owned by orgP, granted to orgA). Hypothesis predicts ACCEPT.
//   - control:   target user org = orgA == grant org. Must ACCEPT (harness sanity).
//   - nonexistent: no user events. Must REJECT (checkUserExists wiring sanity).
//
// Permission check passed to AddUserGrant is the existing tests'
// succeedingUserGrantPermissionCheck (explicit check succeeds), mirroring
// TestCommandSide_AddUserGrant in user_grant_test.go.

import (
	"context"
	"encoding/json"
	"fmt"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"golang.org/x/text/language"

	"github.com/zitadel/zitadel/internal/api/authz"
	"github.com/zitadel/zitadel/internal/domain"
	"github.com/zitadel/zitadel/internal/eventstore"
	esmock "github.com/zitadel/zitadel/internal/eventstore/repository/mock"
	"github.com/zitadel/zitadel/internal/feature"
	id_mock "github.com/zitadel/zitadel/internal/id/mock"
	"github.com/zitadel/zitadel/internal/repository/org"
	"github.com/zitadel/zitadel/internal/repository/project"
	"github.com/zitadel/zitadel/internal/repository/user"
	"github.com/zitadel/zitadel/internal/repository/usergrant"
	"github.com/zitadel/zitadel/internal/eventstore/v1/models"
)

const (
	agent121ProjectOwnerOrg = "orgP"
	agent121GrantOrg        = "orgA"
	agent121ForeignOrg      = "orgC"
	agent121ProjectID       = "project1"
	agent121ProjectGrantID  = "projectgrant1"
	agent121UserID          = "user1"
	agent121RoleKey         = "rolekey1"
	agent121UserGrantID     = "usergrant1"
)

func agent121UserGrant() *domain.UserGrant {
	return &domain.UserGrant{
		UserID:         agent121UserID,
		ProjectID:      agent121ProjectID,
		ProjectGrantID: agent121ProjectGrantID,
		RoleKeys:       []string{agent121RoleKey},
		ObjectRoot: models.ObjectRoot{
			ResourceOwner: agent121GrantOrg,
		},
	}
}

// ---- fake eventstore.Searcher for the improved-performance path ----

type agent121Value struct{ v any }

func (value agent121Value) Unmarshal(ptr any) error {
	b, err := json.Marshal(value.v)
	if err != nil {
		return err
	}
	return json.Unmarshal(b, ptr)
}

func agent121Result(aggType eventstore.AggregateType, aggID, aggRO, objType, objID, field string, val any) *eventstore.SearchResult {
	return &eventstore.SearchResult{
		Aggregate: eventstore.Aggregate{ID: aggID, Type: aggType, ResourceOwner: aggRO},
		Object:    eventstore.Object{Type: objType, ID: objID},
		FieldName: field,
		Value:     agent121Value{v: val},
	}
}

// agent121Searcher mimics the field-store results that
// searchProjectOwnerAndGrantID (1 condition) and
// searchUserGrantPreConditionState (3 conditions) expect for:
// project1 (owner orgP) granted to orgA as projectgrant1 with rolekey1.
type agent121Searcher struct{}

func (agent121Searcher) FillFields(_ context.Context, _ ...eventstore.FillFieldsEvent) error {
	return nil
}

func (agent121Searcher) Search(_ context.Context, conditions ...map[eventstore.FieldType]any) ([]*eventstore.SearchResult, error) {
	if len(conditions) == 1 {
		// searchProjectOwnerAndGrantID(ctx, project1, "")
		return []*eventstore.SearchResult{
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectGrantSearchType, agent121ProjectGrantID,
				project.ProjectGrantGrantedOrgIDSearchField, agent121GrantOrg),
		}, nil
	}
	if len(conditions) >= 3 {
		// searchUserGrantPreConditionState: project state, granted-org state, grant fields
		return []*eventstore.SearchResult{
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectSearchType, agent121ProjectID,
				project.ProjectStateSearchField, domain.ProjectStateActive),
			agent121Result(org.AggregateType, agent121GrantOrg, agent121GrantOrg,
				org.OrgSearchType, agent121GrantOrg,
				org.OrgStateSearchField, domain.OrgStateActive),
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectGrantSearchType, agent121ProjectGrantID,
				project.ProjectGrantGrantedOrgIDSearchField, agent121GrantOrg),
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectGrantSearchType, agent121ProjectGrantID,
				project.ProjectGrantStateSearchField, domain.ProjectGrantStateActive),
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectGrantSearchType, agent121ProjectGrantID,
				project.ProjectGrantRoleKeySearchField, agent121RoleKey),
			agent121Result(project.AggregateType, agent121ProjectID, agent121ProjectOwnerOrg,
				project.ProjectGrantSearchType, agent121ProjectGrantID,
				project.ProjectGrantGrantIDSearchField, agent121ProjectGrantID),
		}, nil
	}
	return nil, fmt.Errorf("agent121Searcher: unexpected %d search conditions", len(conditions))
}

// ---- shared event builders (old path / improved checkUserExists filter) ----

func agent121ExpectedPush(userOrg string) eventstore.Command {
	return usergrant.NewUserGrantAddedEvent(context.Background(),
		&usergrant.NewAggregate(agent121UserGrantID, agent121GrantOrg).Aggregate,
		agent121UserID,
		agent121ProjectID,
		agent121ProjectGrantID,
		[]string{agent121RoleKey},
	).WithOwnerOrgs(userOrg, agent121ProjectOwnerOrg, agent121GrantOrg)
}

func agent121HumanAdded(userOrg string) eventstore.Event {
	return eventFromEventPusher(
		user.NewHumanAddedEvent(context.Background(),
			&user.NewAggregate(agent121UserID, userOrg).Aggregate,
			"username1", "firstname1", "lastname1", "nickname1", "displayname1",
			language.German, domain.GenderMale, "email1", true),
	)
}

func agent121ProjectEvents() []eventstore.Event {
	return []eventstore.Event{
		eventFromEventPusher(
			project.NewProjectAddedEvent(context.Background(),
				&project.NewAggregate(agent121ProjectID, agent121ProjectOwnerOrg).Aggregate,
				"projectname1", true, true, true,
				domain.PrivateLabelingSettingUnspecified),
		),
		eventFromEventPusher(
			project.NewRoleAddedEvent(context.Background(),
				&project.NewAggregate(agent121ProjectID, agent121ProjectOwnerOrg).Aggregate,
				"rolekey1", agent121RoleKey, ""),
		),
		eventFromEventPusher(
			project.NewGrantAddedEvent(context.Background(),
				&project.NewAggregate(agent121ProjectID, agent121ProjectOwnerOrg).Aggregate,
				agent121ProjectGrantID, agent121GrantOrg, []string{agent121RoleKey}),
		),
	}
}

func agent121AssertAccepted(t *testing.T, path string, name string, userOrg string, got *domain.UserGrant, err error) {
	t.Helper()
	fmt.Printf("AGENT121_CASE path=%s case=%s userOrg=%s grantOrg=%s accepted=%v err=%v\n",
		path, name, userOrg, agent121GrantOrg, err == nil, err)
	require.NoError(t, err)
	require.NotNil(t, got)
	assert.Equal(t, agent121UserGrantID, got.AggregateID)
	assert.Equal(t, agent121GrantOrg, got.ResourceOwner)
	assert.Equal(t, agent121UserID, got.UserID)
	assert.Equal(t, agent121ProjectID, got.ProjectID)
	assert.Equal(t, agent121ProjectGrantID, got.ProjectGrantID)
	assert.Equal(t, []string{agent121RoleKey}, got.RoleKeys)
}

func agent121AssertRejected(t *testing.T, path string, name string, err error) {
	t.Helper()
	fmt.Printf("AGENT121_CASE path=%s case=%s userOrg=nonexistent grantOrg=%s accepted=%v err=%v\n",
		path, name, agent121GrantOrg, err == nil, err)
	require.Error(t, err)
}

// TestAgent121ZitadelC1 runs the improved-performance path (feature on) and
// the old precondition path (default mock features, as in existing tests).
func TestAgent121ZitadelC1(t *testing.T) {
	// ---------- improved-performance path ----------
	improvedCtx := func() context.Context {
		return authz.NewMockContext("", agent121GrantOrg, "",
			authz.WithMockFeatures(feature.Features{
				ImprovedPerformance: []feature.ImprovedPerformanceType{feature.ImprovedPerformanceTypeUserGrant},
			}))
	}
	newImprovedCommands := func(t *testing.T, userOrg string, accepted bool) *Commands {
		m := esmock.NewRepo(t)
		if accepted {
			expectFilter(agent121HumanAdded(userOrg))(m)
			expectPush(agent121ExpectedPush(userOrg))(m)
		} else {
			// checkUserExists: filter returns no user events -> precondition error, no Search/Push
			expectFilter()(m)
		}
		es := eventstore.NewEventstore(&eventstore.Config{
			Querier:  m.MockQuerier,
			Pusher:   m.MockPusher,
			Searcher: agent121Searcher{},
		})
		r := &Commands{eventstore: es}
		if accepted {
			r.idGenerator = id_mock.NewIDGeneratorExpectIDs(t, agent121UserGrantID)
		}
		return r
	}

	// ---------- old path (existing harness: expectFilter/expectPush only) ----------
	newOldCommands := func(t *testing.T, userOrg string, accepted bool) *Commands {
		var expects []expect
		if accepted {
			events := append([]eventstore.Event{agent121HumanAdded(userOrg)}, agent121ProjectEvents()...)
			expects = append(expects, expectFilter(events...), expectPush(agent121ExpectedPush(userOrg)))
		} else {
			// project/grant events present, but no user event -> UserExists=false
			expects = append(expects, expectFilter(agent121ProjectEvents()...))
		}
		r := &Commands{eventstore: expectEventstore(expects...)(t)}
		if accepted {
			r.idGenerator = id_mock.NewIDGeneratorExpectIDs(t, agent121UserGrantID)
		}
		return r
	}

	t.Run("improved/foreign-user-orgC", func(t *testing.T) {
		r := newImprovedCommands(t, agent121ForeignOrg, true)
		got, err := r.AddUserGrant(improvedCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertAccepted(t, "improved", "foreign", agent121ForeignOrg, got, err)
	})
	t.Run("improved/control-user-orgA", func(t *testing.T) {
		r := newImprovedCommands(t, agent121GrantOrg, true)
		got, err := r.AddUserGrant(improvedCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertAccepted(t, "improved", "control", agent121GrantOrg, got, err)
	})
	t.Run("improved/nonexistent-user", func(t *testing.T) {
		r := newImprovedCommands(t, "", false)
		_, err := r.AddUserGrant(improvedCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertRejected(t, "improved", "nonexistent", err)
	})

	oldCtx := func() context.Context {
		return authz.NewMockContextWithPermissions("", "", "", []string{domain.RoleProjectOwner})
	}
	t.Run("old/foreign-user-orgC", func(t *testing.T) {
		r := newOldCommands(t, agent121ForeignOrg, true)
		got, err := r.AddUserGrant(oldCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertAccepted(t, "old", "foreign", agent121ForeignOrg, got, err)
	})
	t.Run("old/control-user-orgA", func(t *testing.T) {
		r := newOldCommands(t, agent121GrantOrg, true)
		got, err := r.AddUserGrant(oldCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertAccepted(t, "old", "control", agent121GrantOrg, got, err)
	})
	t.Run("old/nonexistent-user", func(t *testing.T) {
		r := newOldCommands(t, "", false)
		_, err := r.AddUserGrant(oldCtx(), agent121UserGrant(), succeedingUserGrantPermissionCheck)
		agent121AssertRejected(t, "old", "nonexistent", err)
	})
}
