# Agent203 HEALTHCHECKS-C2-VERIFY — skeleton (STEP0)
# Claim: agent195 §C2, hc/accounts/views.py:385-412 create/revoke keys gated
# only on rw membership (REGULAR passes), unlike manager-only invite/remove
# :413-456. Plan: Bob REGULAR(w) POST /projects/<code>/settings/
# {create_key: api_key}; use minted key on /api/v3/checks/ list+pings;
# downgrade Bob to readonly (r); key should still authenticate API;
# Bob revoke attempts recorded. Controls: readonly create denied,
# non-member denied. Booleans only; key values never printed.
# Full test replaces this skeleton in the harness commit.
