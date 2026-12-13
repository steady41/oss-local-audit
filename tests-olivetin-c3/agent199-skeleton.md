# Agent199 OliveTin C3 Verify — skeleton (STEP0)

- Status: in-progress (STEP0 skeleton pushed before deep work)
- Target: OliveTin/OliveTin@f3f581b (agent181 §C3)
- Claims:
  1. ShowLogList never enforced server-side (Init-UI only); GetLogs/GetActionLogs still return entries to Logs-permitted user when policy showLogList=false.
  2. ServerDiagnostics lacks ShowDiagnostics deny that GetDiagnostics has.
  3. DumpVars/DumpPublicIdActionMap rely solely on global insecure flags, no per-user check.
- Plan: trace logs/diagnostics/dump handlers + acl policy struct in local clone; add Go tests in handler packages following existing patterns; one CI harness reuse (agent186/191), max 2 iterations.
- Evidence: ~/bugbounty/oss-local/03-evidence/agent199-olivetin-c3/
- Verdict: pending
