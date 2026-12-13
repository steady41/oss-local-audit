// @vitest-environment node
// Agent208: section.changeCollapsed (homarr @ c29cdaa, packages/api/src/router/section/section-router.ts:13)
// is protectedProcedure only, unlike user-item-state.ts:18 which calls
// throwIfActionForbiddenAsync(..., "view"). Mirrors upstream section.spec.ts setup
// (createDb + createCaller) + board-access/user-item-state controls.
import { stringify } from "superjson";
import { describe, expect, test } from "vitest";

import type { Session } from "@homarr/auth";
import { createId } from "@homarr/common";
import { eq } from "@homarr/db";
import { boardUserPermissions, boards, items, sectionCollapseStates, sections, users } from "@homarr/db/schema";
import { createDb } from "@homarr/db/test";

import { sectionRouter } from "../section/section-router";
import { userItemStateRouter } from "../user-item-state";

const sessionFor = (userId: string): Session => ({
  user: { id: userId, permissions: [], colorScheme: "light" },
  expires: new Date().toISOString(),
});
const log = (name: string, value: unknown) => console.log(`AGENT208_${name}=${String(value)}`);
const codeOf = (e: unknown) => (e as { code?: string }).code ?? String(e);

describe("agent208 section.changeCollapsed board-view check", () => {
  test("attacker without board view writes own collapse state; viewer works; anon rejected; user-item-state denied", async () => {
    const db = createDb();
    const ownerId = createId();
    const attackerId = createId();
    const viewerId = createId();
    const boardId = createId();
    const sectionId = createId();
    const emptySectionId = createId();
    const unknownSectionId = createId();
    const itemId = createId();

    await db.insert(users).values([{ id: ownerId }, { id: attackerId }, { id: viewerId }]);
    // Private board created by owner; attacker is neither creator nor granted any permission.
    await db.insert(boards).values({ id: boardId, name: createId(), creatorId: ownerId, isPublic: false });
    await db.insert(boardUserPermissions).values({ boardId, userId: viewerId, permission: "view" });
    await db.insert(sections).values({
      id: sectionId,
      boardId,
      kind: "container",
      options: stringify({ collapsible: true }),
    });
    await db.insert(sections).values({ id: emptySectionId, boardId, kind: "empty", xOffset: 0, yOffset: 0 });
    await db.insert(items).values({ id: itemId, boardId, kind: "notebook" });

    const attackerSection = sectionRouter.createCaller({ db, deviceType: undefined, session: sessionFor(attackerId) });
    const viewerSection = sectionRouter.createCaller({ db, deviceType: undefined, session: sessionFor(viewerId) });
    const anonSection = sectionRouter.createCaller({ db, deviceType: undefined, session: null });
    const attackerItemState = userItemStateRouter.createCaller({
      db,
      deviceType: undefined,
      session: sessionFor(attackerId),
    });
    const viewerItemState = userItemStateRouter.createCaller({ db, deviceType: undefined, session: sessionFor(viewerId) });

    const attackerPermRows = await db.query.boardUserPermissions.findMany({
      where: eq(boardUserPermissions.userId, attackerId),
    });
    log("ATTACKER_NO_BOARD_VIEW_PERMISSION", attackerPermRows.length === 0);
    log("BOARD_PRIVATE_NOT_PUBLIC", true);
    log("BOARD_CREATOR_IS_OWNER_NOT_ATTACKER", true);

    // Existence oracle probes (attacker, authenticated, no board view).
    let unknownCode = "";
    try {
      await attackerSection.changeCollapsed({ sectionId: unknownSectionId, collapsed: true });
    } catch (e) {
      unknownCode = codeOf(e);
    }
    log("ATTACKER_UNKNOWN_SECTION_CODE", unknownCode || "OK");
    log("ATTACKER_UNKNOWN_NOT_FOUND", unknownCode === "NOT_FOUND");

    let emptyCode = "";
    try {
      await attackerSection.changeCollapsed({ sectionId: emptySectionId, collapsed: true });
    } catch (e) {
      emptyCode = codeOf(e);
    }
    log("ATTACKER_EMPTY_SECTION_CODE", emptyCode || "OK");
    log("ATTACKER_EMPTY_BAD_REQUEST", emptyCode === "BAD_REQUEST");

    // Primary: attacker on owner's private collapsible section.
    let attackerCode = "";
    let attackerSuccess = false;
    try {
      await attackerSection.changeCollapsed({ sectionId, collapsed: true });
      attackerSuccess = true;
    } catch (e) {
      attackerCode = codeOf(e);
    }
    const statesAfterAttacker = await db.query.sectionCollapseStates.findMany({
      where: eq(sectionCollapseStates.sectionId, sectionId),
    });
    const attackerState = statesAfterAttacker.find((s) => s.userId === attackerId);
    const attackerPersisted = attackerSuccess && attackerState?.collapsed === true;
    log("ATTACKER_CHANGE_COLLAPSED_CODE", attackerSuccess ? "OK" : attackerCode);
    log("ATTACKER_CHANGE_COLLAPSED_SUCCEEDED", attackerSuccess);
    log("ATTACKER_COLLAPSE_STATE_PERSISTED", attackerPersisted);
    log("ATTACKER_STATE_COUNT", statesAfterAttacker.filter((s) => s.userId === attackerId).length);
    log("ORACLE_DISTINGUISHES_UNKNOWN_EMPTY_SUCCESS", unknownCode === "NOT_FOUND" && emptyCode === "BAD_REQUEST" && attackerSuccess);

    // Control: board viewer change works.
    let viewerCode = "";
    let viewerSuccess = false;
    try {
      await viewerSection.changeCollapsed({ sectionId, collapsed: false });
      viewerSuccess = true;
    } catch (e) {
      viewerCode = codeOf(e);
    }
    const statesAfterViewer = await db.query.sectionCollapseStates.findMany({
      where: eq(sectionCollapseStates.sectionId, sectionId),
    });
    const viewerState = statesAfterViewer.find((s) => s.userId === viewerId);
    const viewerPersisted = viewerSuccess && viewerState?.collapsed === false;
    log("VIEWER_CHANGE_COLLAPSED_CODE", viewerSuccess ? "OK" : viewerCode);
    log("VIEWER_CHANGE_COLLAPSED_SUCCEEDED", viewerSuccess);
    log("VIEWER_COLLAPSE_STATE_PERSISTED", viewerPersisted);

    // Control: unauthenticated caller rejected by protectedProcedure.
    let anonCode = "";
    try {
      await anonSection.changeCollapsed({ sectionId, collapsed: true });
    } catch (e) {
      anonCode = codeOf(e);
    }
    log("ANON_CHANGE_COLLAPSED_CODE", anonCode || "OK");
    log("ANON_UNAUTHORIZED", anonCode === "UNAUTHORIZED");

    // Contrast control: user-item-state checks board view (denied for attacker, ok for viewer).
    let uisAttackerCode = "";
    let uisAttackerSuccess = false;
    try {
      await attackerItemState.get({ itemId });
      uisAttackerSuccess = true;
    } catch (e) {
      uisAttackerCode = codeOf(e);
    }
    log("UIS_ATTACKER_CODE", uisAttackerSuccess ? "OK" : uisAttackerCode);
    log("UIS_ATTACKER_DENIED_NOT_FOUND", uisAttackerCode === "NOT_FOUND");
    log("UIS_ATTACKER_SUCCEEDED", uisAttackerSuccess);

    let uisViewerSuccess = false;
    let uisViewerCode = "";
    try {
      await viewerItemState.get({ itemId });
      uisViewerSuccess = true;
    } catch (e) {
      uisViewerCode = codeOf(e);
    }
    log("UIS_VIEWER_CODE", uisViewerSuccess ? "OK" : uisViewerCode);
    log("UIS_VIEWER_SUCCEEDED", uisViewerSuccess);

    // Predicted (agent198 C1): missing board check lets attacker succeed + persist.
    expect(attackerSuccess).toBe(true);
    expect(attackerPersisted).toBe(true);
    expect(viewerSuccess).toBe(true);
    expect(viewerPersisted).toBe(true);
    expect(anonCode).toBe("UNAUTHORIZED");
    expect(uisAttackerCode).toBe("NOT_FOUND");
    expect(uisViewerSuccess).toBe(true);
  });
});
