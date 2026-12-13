package api

import (
	"context"
	"os"
	"strings"
	"testing"

	"connectrpc.com/connect"
	"github.com/google/uuid"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	apiv1 "github.com/OliveTin/OliveTin/gen/olivetin/api/v1"
	config "github.com/OliveTin/OliveTin/internal/config"
	"github.com/OliveTin/OliveTin/internal/executor"
	"github.com/OliveTin/OliveTin/internal/installationinfo"
)

// Agent199: verify agent181 C3 (policy-enforcement gaps).
//
// In-package api tests (existing pattern: api_logs_filter_test.go,
// api_config_issues_test.go, buildExecWithoutLogsTestConfig in api_test.go).
// Real handlers via the ConnectRPC test server, users via the trusted
// X-Ot-User header (cfg.AuthHttpHeaderUsername), one seeded finished log
// entry (finishedLogEntry/SetLog, as TestGetLogsFilterExpression).
//
// Config: DefaultPermissions all false (no aclCheck fallback grant),
// DefaultPolicy ShowLogList/ShowDiagnostics/ShowVersionNumber all false.
//   - runner:      View+Exec true, Logs false, policy all false (prompt-literal user)
//   - logviewer:   View+Exec+Logs true, policy all false (agent181 C3 user)
//   - policyadmin: all permissions true, policy all true (additive-only builder
//     can only turn policy values on above the default, hence default false)
//
// DumpVars with the global insecure flag on prints the template context
// (incl. the process environment) to server stdout via fmt.Printf
// (api.go:1023) and never populates DumpVarsResponse.Contents. The test
// redirects os.Stdout to /dev/null around that one call and prints
// booleans only, so no values reach the log.

func agent199Request[T any](username string, msg *T) *connect.Request[T] {
	req := connect.NewRequest(msg)
	req.Header().Set("X-Ot-User", username)
	return req
}

func agent199C3Config(allowDumps bool) *config.Config {
	cfg := config.DefaultConfig()
	cfg.AuthHttpHeaderUsername = "X-Ot-User"
	cfg.DefaultPermissions = config.PermissionsList{View: false, Exec: false, Logs: false, Kill: false}
	cfg.DefaultPolicy.ShowDiagnostics = false
	cfg.DefaultPolicy.ShowLogList = false
	cfg.DefaultPolicy.ShowVersionNumber = false
	cfg.InsecureAllowDumpVars = allowDumps
	cfg.InsecureAllowDumpServerDiagnostics = allowDumps
	cfg.InsecureAllowDumpActionMap = allowDumps
	cfg.Actions = []*config.Action{
		{ID: "agent199_action", Title: "Agent199 Action", Shell: "echo agent199"},
	}
	cfg.AccessControlLists = []*config.AccessControlList{
		{
			Name:             "runner-acl",
			MatchUsernames:   []string{"runner"},
			AddToEveryAction: true,
			Permissions:      config.PermissionsList{View: true, Exec: true, Logs: false, Kill: false},
		},
		{
			Name:             "logviewer-acl",
			MatchUsernames:   []string{"logviewer"},
			AddToEveryAction: true,
			Permissions:      config.PermissionsList{View: true, Exec: true, Logs: true, Kill: false},
		},
		{
			Name:             "policyadmin-acl",
			MatchUsernames:   []string{"policyadmin"},
			AddToEveryAction: true,
			Permissions:      config.PermissionsList{View: true, Exec: true, Logs: true, Kill: true},
			Policy:           config.ConfigurationPolicy{ShowDiagnostics: true, ShowLogList: true, ShowVersionNumber: true},
		},
	}
	return cfg
}

func TestAgent199OliveTinC3PolicyGaps(t *testing.T) {
	cfg := agent199C3Config(true)

	// ServerDiagnostics marshals installationinfo.Config, a package global
	// set only by main (main.go:302); nil in unit tests (iteration 1
	// panicked in configToServerDiagnostics before any policy logic).
	prevDiagnosticsConfig := installationinfo.Config
	installationinfo.Config = cfg
	defer func() { installationinfo.Config = prevDiagnosticsConfig }()
	ex := executor.DefaultExecutor(cfg)
	ex.RebuildActionMap()
	binding := ex.FindBindingWithNoEntity(cfg.Actions[0])
	require.NotNil(t, binding)

	trackingID := ex.SetLog(uuid.NewString(), finishedLogEntry(binding, "Agent199 Action", "Completed"))
	require.NotEmpty(t, trackingID)

	ts, client := getNewTestServerAndClientWithExecutor(cfg, ex)
	defer ts.Close()
	ctx := context.Background()

	// Effective policy as reported by Init (policy is copied there; the
	// question under test is whether handlers other than Init enforce it).
	initLV, err := client.Init(ctx, agent199Request("logviewer", &apiv1.InitRequest{}))
	require.NoError(t, err)
	initPA, err := client.Init(ctx, agent199Request("policyadmin", &apiv1.InitRequest{}))
	require.NoError(t, err)

	logviewerPolicyAllFalse := !initLV.Msg.ShowLogList && !initLV.Msg.ShowDiagnostics &&
		!initLV.Msg.EffectivePolicy.GetShowLogList() && !initLV.Msg.EffectivePolicy.GetShowDiagnostics()
	policyadminPolicyTrue := initPA.Msg.ShowLogList && initPA.Msg.ShowDiagnostics

	// Logs: runner (Logs=false) vs logviewer (Logs=true, ShowLogList=false)
	// vs policyadmin (Logs=true, ShowLogList=true control).
	logsCountGt0 := map[string]bool{}
	for _, username := range []string{"runner", "logviewer", "policyadmin"} {
		resp, err := client.GetLogs(ctx, agent199Request(username, &apiv1.GetLogsRequest{}))
		require.NoError(t, err, "GetLogs as %s", username)
		logsCountGt0[username] = len(resp.Msg.Logs) > 0
	}

	// ExecutionStatus by tracking ID: same Logs ACL gate, no ShowLogList check.
	statusLV, errLV := client.ExecutionStatus(ctx, agent199Request("logviewer",
		&apiv1.ExecutionStatusRequest{ExecutionTrackingId: trackingID}))
	statusRunner, errRunner := client.ExecutionStatus(ctx, agent199Request("runner",
		&apiv1.ExecutionStatusRequest{ExecutionTrackingId: trackingID}))

	execStatusLVAllowed := errLV == nil && statusLV != nil && statusLV.Msg.GetLogEntry() != nil
	execStatusRunnerDenied := errRunner != nil && connect.CodeOf(errRunner) == connect.CodePermissionDenied &&
		statusRunner == nil

	// Diagnostics siblings: GetDiagnostics enforces ShowDiagnostics;
	// ServerDiagnostics (api.go:992-1007) has no such deny.
	_, getDiagLVErr := client.GetDiagnostics(ctx, agent199Request("logviewer", &apiv1.GetDiagnosticsRequest{}))
	_, getDiagPAErr := client.GetDiagnostics(ctx, agent199Request("policyadmin", &apiv1.GetDiagnosticsRequest{}))
	serverDiagLV, serverDiagLVErr := client.ServerDiagnostics(ctx, agent199Request("logviewer", &apiv1.ServerDiagnosticsRequest{}))
	_, serverDiagPAErr := client.ServerDiagnostics(ctx, agent199Request("policyadmin", &apiv1.ServerDiagnosticsRequest{}))

	getDiagLVDenied := getDiagLVErr != nil && connect.CodeOf(getDiagLVErr) == connect.CodePermissionDenied
	serverDiagLVAllowed := serverDiagLVErr == nil && serverDiagLV != nil && len(serverDiagLV.Msg.GetAlert()) > 0

	// DumpVars as logviewer (non-admin, no diagnostics policy), global
	// insecure flag on. Stdout redirected: the handler fmt.Printf's the
	// template context (incl. environment) to server stdout.
	realStdout := os.Stdout
	devNull, err := os.OpenFile(os.DevNull, os.O_WRONLY, 0)
	require.NoError(t, err)
	os.Stdout = devNull
	dumpVarsResp, dumpVarsErr := client.DumpVars(ctx, agent199Request("logviewer", &apiv1.DumpVarsRequest{}))
	os.Stdout = realStdout
	require.NoError(t, devNull.Close())

	dumpVarsNoError := dumpVarsErr == nil && dumpVarsResp != nil
	dumpVarsContentsGt0 := dumpVarsNoError && len(dumpVarsResp.Msg.GetContents()) > 0
	dumpVarsAlertEnabled := dumpVarsNoError && strings.Contains(dumpVarsResp.Msg.GetAlert(), "has been enabled")

	// DumpPublicIdActionMap as logviewer, global insecure flag on.
	dumpActionResp, dumpActionErr := client.DumpPublicIdActionMap(ctx,
		agent199Request("logviewer", &apiv1.DumpPublicIdActionMapRequest{}))
	dumpActionNoError := dumpActionErr == nil && dumpActionResp != nil
	dumpActionContentsGt0 := dumpActionNoError && len(dumpActionResp.Msg.GetContents()) > 0

	// Flag-off control server: both dump handlers must stay gated by the
	// global flags (canned alerts, no contents) even for the same user.
	cfgOff := agent199C3Config(false)
	exOff := executor.DefaultExecutor(cfgOff)
	exOff.RebuildActionMap()
	tsOff, clientOff := getNewTestServerAndClientWithExecutor(cfgOff, exOff)
	defer tsOff.Close()

	dumpVarsOffResp, dumpVarsOffErr := clientOff.DumpVars(ctx, agent199Request("logviewer", &apiv1.DumpVarsRequest{}))
	dumpActionOffResp, dumpActionOffErr := clientOff.DumpPublicIdActionMap(ctx,
		agent199Request("logviewer", &apiv1.DumpPublicIdActionMapRequest{}))
	dumpVarsOffNoError := dumpVarsOffErr == nil && dumpVarsOffResp != nil
	dumpVarsOffContentsGt0 := dumpVarsOffNoError && len(dumpVarsOffResp.Msg.GetContents()) > 0
	dumpActionOffNoError := dumpActionOffErr == nil && dumpActionOffResp != nil
	dumpActionOffContentsGt0 := dumpActionOffNoError && len(dumpActionOffResp.Msg.GetContents()) > 0

	defaultPermsFalse := !cfg.DefaultPermissions.View && !cfg.DefaultPermissions.Exec &&
		!cfg.DefaultPermissions.Logs && !cfg.DefaultPermissions.Kill
	defaultPolicyFalse := !cfg.DefaultPolicy.ShowLogList && !cfg.DefaultPolicy.ShowDiagnostics

	t.Logf("AGENT199_RESULTS logviewer_policy_showloglist_false=%v logviewer_policy_showdiag_false=%v policyadmin_policy_true=%v runner_logs_gt0=%v logviewer_logs_gt0=%v policyadmin_logs_gt0=%v execstatus_logviewer_allowed=%v execstatus_runner_denied=%v getdiagnostics_logviewer_denied=%v getdiagnostics_policyadmin_noerror=%v serverdiagnostics_logviewer_allowed=%v serverdiagnostics_policyadmin_noerror=%v serverdiagnostics_logviewer_alert_nonempty=%v dumpvars_noerror=%v dumpvars_contents_gt0=%v dumpvars_alert_enabled=%v dumpactionmap_noerror=%v dumpactionmap_contents_gt0=%v dumpvars_flagoff_contents_gt0=%v dumpactionmap_flagoff_contents_gt0=%v dump_flags_on=%v default_perms_false=%v default_policy_false=%v",
		!initLV.Msg.ShowLogList, !initLV.Msg.ShowDiagnostics, policyadminPolicyTrue,
		logsCountGt0["runner"], logsCountGt0["logviewer"], logsCountGt0["policyadmin"],
		execStatusLVAllowed, execStatusRunnerDenied,
		getDiagLVDenied, getDiagPAErr == nil,
		serverDiagLVAllowed, serverDiagPAErr == nil, serverDiagLVAllowed,
		dumpVarsNoError, dumpVarsContentsGt0, dumpVarsAlertEnabled,
		dumpActionNoError, dumpActionContentsGt0,
		dumpVarsOffContentsGt0, dumpActionOffContentsGt0,
		cfg.InsecureAllowDumpVars && cfg.InsecureAllowDumpServerDiagnostics && cfg.InsecureAllowDumpActionMap,
		defaultPermsFalse, defaultPolicyFalse)

	assert.True(t, defaultPermsFalse, "defaultPermissions must all be false")
	assert.True(t, defaultPolicyFalse, "defaultPolicy showLogList/showDiagnostics must be false")
	assert.True(t, logviewerPolicyAllFalse, "logviewer EffectivePolicy must be all false")
	assert.True(t, policyadminPolicyTrue, "policyadmin EffectivePolicy must be turned on by its ACL")

	assert.False(t, logsCountGt0["runner"],
		"C3 control: exec=true/view=true/logs=false user must get no log entries (per-action Logs filter)")
	assert.True(t, logsCountGt0["logviewer"],
		"C3: Logs=true user with ShowLogList=false still gets log entries (policy never enforced)")
	assert.True(t, logsCountGt0["policyadmin"], "control: policyadmin must get log entries")

	assert.True(t, execStatusLVAllowed,
		"C3: ExecutionStatus returns the entry to a ShowLogList=false user with Logs=true")
	assert.True(t, execStatusRunnerDenied,
		"control: ExecutionStatus must deny a Logs=false user")

	assert.True(t, getDiagLVDenied, "control: GetDiagnostics must deny ShowDiagnostics=false user")
	assert.NoError(t, getDiagPAErr, "control: GetDiagnostics must allow ShowDiagnostics=true user")
	assert.NoError(t, serverDiagLVErr,
		"C3: ServerDiagnostics must (incorrectly) answer a ShowDiagnostics=false user")
	assert.True(t, serverDiagLVAllowed, "C3: ServerDiagnostics alert must be non-empty for logviewer")
	assert.NoError(t, serverDiagPAErr, "control: ServerDiagnostics must allow policyadmin")

	assert.NoError(t, dumpVarsErr, "DumpVars call must not error for logviewer when flag is on")
	assert.True(t, dumpVarsAlertEnabled,
		"C3: DumpVars must report dumping enabled to a non-admin user when the global flag is on")
	assert.False(t, dumpVarsContentsGt0,
		"C3 nuance: DumpVarsResponse.Contents is never populated by the handler (vars go to server stdout only)")

	assert.NoError(t, dumpActionErr, "DumpPublicIdActionMap call must not error for logviewer when flag is on")
	assert.True(t, dumpActionContentsGt0,
		"C3: DumpPublicIdActionMap must return binding contents to a non-admin user when the global flag is on")

	assert.NoError(t, dumpVarsOffErr)
	assert.False(t, dumpVarsOffContentsGt0, "control: DumpVars contents must stay empty when the global flag is off")
	assert.NoError(t, dumpActionOffErr)
	assert.False(t, dumpActionOffContentsGt0, "control: DumpPublicIdActionMap contents must stay empty when the global flag is off")
}
