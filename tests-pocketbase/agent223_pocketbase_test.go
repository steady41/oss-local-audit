package apis_test

import (
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"

	"github.com/pocketbase/pocketbase/core"
	"github.com/pocketbase/pocketbase/tests"
	"github.com/pocketbase/pocketbase/tools/types"
)

// Agent223: agent218 C1 verification.
// demo2 (public base collection in the test fixtures) is repurposed in
// BeforeTestFunc following the exact ApiScenario style of
// record_crud_test.go (FindCollectionByNameOrId + Save rules):
//   - ViewRule:   owner = @request.auth.id          (owner-only)
//   - UpdateRule: @request.auth.verified = true     (verified non-owner role)
// The existing record 0yxhwia2amd8gec gets owner=<users test id> and
// note=<marker>. Attacker is users oap640cot4yru2s (verified=1 in fixtures,
// not the owner). Only booleans/statuses are printed; the marker value
// itself stays in this fixture and is never printed.
func TestAgent223PocketBaseC1(t *testing.T) {
	marker := "ZZMARKER223"
	const recordID = "0yxhwia2amd8gec"
	const ownerID = "4q1xlclmfloku33" // users, test@example.com

	// fixture tokens copied from record_crud_test.go scenarios
	const ownerToken = "eyJhbGciOiJIUzI1NiJ9.eyJpZCI6IjRxMXhsY2xtZmxva3UzMyIsInR5cGUiOiJhdXRoIiwiY29sbGVjdGlvbklkIjoiX3BiX3VzZXJzX2F1dGhfIiwiZXhwIjoyNTI0NjA0NDYxLCJyZWZyZXNoYWJsZSI6dHJ1ZX0.ZT3F0Z3iM-xbGgSG3LEKiEzHrPHr8t8IuHLZGGNuxLo"
	const attackerToken = "eyJhbGciOiJIUzI1NiJ9.eyJpZCI6Im9hcDY0MGNvdDR5cnUycyIsInR5cGUiOiJhdXRoIiwiY29sbGVjdGlvbklkIjoiX3BiX3VzZXJzX2F1dGhfIiwiZXhwIjoyNTI0NjA0NDYxLCJyZWZyZXNoYWJsZSI6dHJ1ZX0.GfJo6EHIobgas_AXt-M-tj5IoQendPnrkMSe9ExuSEY"
	const superuserToken = "eyJhbGciOiJIUzI1NiJ9.eyJpZCI6InN5d2JoZWNuaDQ2cmhtMCIsInR5cGUiOiJhdXRoIiwiY29sbGVjdGlvbklkIjoicGJjXzMxNDI2MzU4MjMiLCJleHAiOjI1MjQ2MDQ0NjEsInJlZnJlc2hhYmxlIjp0cnVlfQ.UXgO3j-0BumcugrFjbd7j0M4MQvbrLggLlcu_YNGjoY"

	var getStatus, patchStatus, ownerGetStatus, superuserGetStatus int
	var markerInPatch, markerInGet bool

	setup223 := func(t testing.TB, app *tests.TestApp, e *core.ServeEvent) {
		collection, err := app.FindCollectionByNameOrId("demo2")
		if err != nil {
			t.Fatalf("agent223: find demo2: %v", err)
		}
		if collection.Fields.GetByName("owner") == nil {
			collection.Fields.Add(&core.TextField{Name: "owner"})
		}
		if collection.Fields.GetByName("note") == nil {
			collection.Fields.Add(&core.TextField{Name: "note"})
		}
		collection.ViewRule = types.Pointer("owner = @request.auth.id")
		collection.UpdateRule = types.Pointer("@request.auth.verified = true")
		if err := app.Save(collection); err != nil {
			t.Fatalf("agent223: save demo2 rules: %v", err)
		}
		record, err := app.FindRecordById(collection, recordID)
		if err != nil {
			t.Fatalf("agent223: find record: %v", err)
		}
		record.Set("owner", ownerID)
		record.Set("note", marker)
		if err := app.Save(record); err != nil {
			t.Fatalf("agent223: save record: %v", err)
		}
	}

	capture := func(status *int, markerPresent *bool) func(t testing.TB, app *tests.TestApp, res *http.Response) {
		return func(t testing.TB, app *tests.TestApp, res *http.Response) {
			*status = res.StatusCode
			if markerPresent != nil && res.Body != nil {
				b, _ := io.ReadAll(res.Body)
				*markerPresent = strings.Contains(string(b), marker)
			}
		}
	}

	scenarios := []tests.ApiScenario{
		{
			Name:   "agent223 non-owner verified GET denied",
			Method: http.MethodGet,
			URL:    "/api/collections/demo2/records/" + recordID,
			Headers: map[string]string{
				"Authorization": attackerToken,
			},
			BeforeTestFunc: setup223,
			AfterTestFunc:  capture(&getStatus, &markerInGet),
			ExpectedStatus: 404,
			ExpectedContent: []string{
				`"data":{}`,
			},
			ExpectedEvents: map[string]int{"*": 0},
		},
		{
			Name:   "agent223 non-owner verified PATCH returns full record",
			Method: http.MethodPatch,
			URL:    "/api/collections/demo2/records/" + recordID,
			Body:   strings.NewReader(`{"title":"newtitle223"}`),
			Headers: map[string]string{
				"Authorization": attackerToken,
			},
			BeforeTestFunc: setup223,
			AfterTestFunc:  capture(&patchStatus, &markerInPatch),
			ExpectedStatus: 200,
			ExpectedContent: []string{
				`"id":"` + recordID + `"`,
				`"collectionName":"demo2"`,
				`"title":"newtitle223"`,
				`"note":"` + marker + `"`,
			},
			ExpectedEvents: map[string]int{
				"*":                          0,
				"OnRecordUpdateRequest":      1,
				"OnModelUpdate":              1,
				"OnModelUpdateExecute":       1,
				"OnModelAfterUpdateSuccess":  1,
				"OnRecordUpdate":             1,
				"OnRecordUpdateExecute":      1,
				"OnRecordAfterUpdateSuccess": 1,
				"OnModelValidate":            1,
				"OnRecordValidate":           1,
				"OnRecordEnrich":             1,
			},
		},
		{
			Name:   "agent223 owner GET control",
			Method: http.MethodGet,
			URL:    "/api/collections/demo2/records/" + recordID,
			Headers: map[string]string{
				"Authorization": ownerToken,
			},
			BeforeTestFunc: setup223,
			AfterTestFunc:  capture(&ownerGetStatus, nil),
			ExpectedStatus: 200,
			ExpectedContent: []string{
				`"id":"` + recordID + `"`,
				`"collectionName":"demo2"`,
			},
			ExpectedEvents: map[string]int{
				"*":                   0,
				"OnRecordViewRequest": 1,
				"OnRecordEnrich":      1,
			},
		},
		{
			Name:   "agent223 superuser GET sanity",
			Method: http.MethodGet,
			URL:    "/api/collections/demo2/records/" + recordID,
			Headers: map[string]string{
				"Authorization": superuserToken,
			},
			BeforeTestFunc: setup223,
			AfterTestFunc:  capture(&superuserGetStatus, nil),
			ExpectedStatus: 200,
			ExpectedContent: []string{
				`"id":"` + recordID + `"`,
				`"collectionName":"demo2"`,
			},
			ExpectedEvents: map[string]int{
				"*":                   0,
				"OnRecordViewRequest": 1,
				"OnRecordEnrich":      1,
			},
		},
	}

	for _, scenario := range scenarios {
		scenario.Test(t)
	}

	fmt.Printf("AGENT223_RESULTS get_status=%d patch_status=%d marker_in_response=%t control_owner_get=%d superuser_get=%d marker_in_get=%t\n",
		getStatus, patchStatus, markerInPatch, ownerGetStatus, superuserGetStatus, markerInGet)

	if getStatus != 404 {
		t.Errorf("get_status=%d want 404", getStatus)
	}
	if patchStatus != 200 {
		t.Errorf("patch_status=%d want 200", patchStatus)
	}
	if !markerInPatch {
		t.Errorf("marker_in_response=false want true")
	}
	if ownerGetStatus != 200 {
		t.Errorf("control_owner_get=%d want 200", ownerGetStatus)
	}
	if superuserGetStatus != 200 {
		t.Errorf("superuser_get=%d want 200", superuserGetStatus)
	}
}
