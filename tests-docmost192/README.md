# Agent192 Docmost C2 verify (skeleton)
Claim agent159 §C2: POST /pages/info + /pages/history (+history/info) never check deletedAt; Reader retaining UUID reads trashed page; trash list requires space Edit; non-member dead.
Plan: reuse agent166 workflow (extended as agent192 workflow), run agent166 sanity spec, writer creates ZZMARKER192 page + DB-seeded history row (simulating collab recorder), trashes via POST /pages/delete, reader probes info/history/trash-list, writer trash-list control, outsider info control. Booleans only.
