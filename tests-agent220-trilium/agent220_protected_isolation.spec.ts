import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import becca from "../../becca/becca";
import { load } from "../../becca/becca_loader";
import { getContext } from "../../services/context";
import protectedSession from "../../services/protected_session";
import { getSql } from "../../services/sql/index";
import ws from "../../services/ws";
import { createTextNote } from "../../test/api_fixtures";
import { CoreApiTester } from "../../test/api_tester";

/**
 * Agent220 verification of agent215 C1/C6: the protected-session data key is a
 * module global (protected_session.ts:5), set by POST /api/login/protected
 * with no binding to the calling session. Session A enters the protected
 * session through the real login route; a second client (apiB) that never
 * calls that route then reads the protected note through the real
 * GET /api/notes/:id and /blob handlers (routes/api/notes.ts:37-43).
 * Fixture password "demo1234" is the upstream test-fixture password
 * (login.spec.ts), used only here in CI.
 */
const TITLE = "ZZMARKER220-title";
const CONTENT = "<p>ZZMARKER220-content</p>";
const PASSWORD = "demo1234";

let apiA: CoreApiTester;
let apiB: CoreApiTester;

describe("Agent220 protected-session isolation (core)", () => {
    beforeAll(() => {
        apiA = CoreApiTester.build();
        apiB = CoreApiTester.build();
    });

    afterEach(async () => {
        try {
            if (protectedSession.isProtectedSessionAvailable()) {
                await apiA.post("/api/logout/protected");
            }
        } catch {
            // Cleanup only; the printed booleans below are the verdict.
        }
        protectedSession.resetDataKey();
        vi.restoreAllMocks();
    });

    it("second client that never entered reads plaintext after A enters, but not while locked", async () => {
        vi.spyOn(ws, "sendMessageToAllClients").mockImplementation(() => {});
        protectedSession.resetDataKey();

        const { noteId } = await createTextNote(apiA, { title: TITLE, content: CONTENT });

        // Session A enters the protected session via the real route (login.ts:30 setDataKey).
        const loginA = await apiA.post<{ success: boolean }>("/api/login/protected", {
            body: { password: PASSWORD }
        });
        expect(loginA.body.success).toBe(true);
        expect(protectedSession.isProtectedSessionAvailable()).toBe(true);

        // A protects the note through the real route; DB title/content become ciphertext.
        const protectRes = await apiA.put(`/api/notes/${noteId}/protect/1`);
        expect(protectRes.status).toBe(204);
        const dbTitle = getSql().getValue<string | null>(
            "SELECT title FROM notes WHERE noteId = ?", [ noteId ]);
        const dbTitleIsCiphertext = typeof dbTitle === "string" && dbTitle.length > 0 && !dbTitle.includes("ZZMARKER220");

        // A leaves the protected session (real logout route) and becca reloads
        // from disk, so protected titles are ciphertext in memory again.
        const logoutRes = await apiA.post("/api/logout/protected");
        expect(logoutRes.status).toBe(204);
        expect(protectedSession.isProtectedSessionAvailable()).toBe(false);
        getContext().init(() => load());

        // Locked control: fresh client B (never entered) reads via the real handlers.
        const lockedNote = await apiB.get<{ title: string; isProtected: boolean }>(`/api/notes/${noteId}`);
        const lockedBlob = await apiB.get<{ content: string }>(`/api/notes/${noteId}/blob`);
        const lockedTitleOrProtected = becca.getNoteOrThrow(noteId).getTitleOrProtected();
        const locked_B_denied =
            lockedNote.status === 200
            && !String(lockedNote.body.title).includes("ZZMARKER220")
            && lockedTitleOrProtected === "[protected]"
            && lockedBlob.body.content === "";

        // Session A (only A) re-enters the protected session via the real route.
        // This emits ENTER_PROTECTED_SESSION, decrypting all protected titles in becca.
        const loginA2 = await apiA.post<{ success: boolean }>("/api/login/protected", {
            body: { password: PASSWORD }
        });
        expect(loginA2.body.success).toBe(true);

        // B reads again without ever calling /api/login/protected itself.
        const afterNote = await apiB.get<{ title: string; isProtected: boolean }>(`/api/notes/${noteId}`);
        const afterBlob = await apiB.get<{ content: string }>(`/api/notes/${noteId}/blob`);
        // ETAPI mapper title is exactly note.getTitleOrProtected() (etapi/mappers.ts mapNoteToPojo).
        const etapiTitle = becca.getNoteOrThrow(noteId).getTitleOrProtected();
        const after_A_enter_B_reads =
            afterNote.status === 200
            && afterNote.body.title === TITLE
            && String(afterBlob.body.content).includes("ZZMARKER220-content");
        const etapi_title_plaintext = etapiTitle === TITLE;

        console.log(`AGENT220 locked_B_denied=${locked_B_denied} after_A_enter_B_reads=${after_A_enter_B_reads} etapi_title_plaintext=${etapi_title_plaintext} db_title_ciphertext=${dbTitleIsCiphertext} locked_note_status=${lockedNote.status} locked_blob_status=${lockedBlob.status} after_note_status=${afterNote.status} after_blob_status=${afterBlob.status} protect_status=${protectRes.status}`);

        expect(dbTitleIsCiphertext).toBe(true);
        expect(locked_B_denied).toBe(true);
        expect(after_A_enter_B_reads).toBe(true);
        expect(etapi_title_plaintext).toBe(true);
    });
});
