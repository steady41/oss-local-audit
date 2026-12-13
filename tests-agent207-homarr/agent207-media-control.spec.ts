// @vitest-environment node
// Agent207 control: tRPC media.getPaginated/deleteMedia are creator-scoped / auth-gated,
// unlike the /api/user-medias/[id] route handler. Mirrors packages/api media.spec setup.
import { describe, expect, test } from "vitest";

import type { Session } from "@homarr/auth";
import { createId } from "@homarr/common";
import { medias, users } from "@homarr/db/schema";
import { createDb } from "@homarr/db/test";

import { mediaRouter } from "../medias/media-router";

const MARKER = "ZZMARKER207-secret-media-bytes";
const sessionFor = (userId: string): Session => ({
  user: { id: userId, permissions: [], colorScheme: "light" },
  expires: new Date().toISOString(),
});
const log = (name: string, value: unknown) => console.log(`AGENT207_${name}=${String(value)}`);

describe("agent207 control media tRPC creator-scoping", () => {
  test("anon getPaginated UNAUTHORIZED; non-owner sees none + cannot delete; owner sees/deletes", async () => {
    const db = createDb();
    const ownerId = createId();
    const otherId = createId();
    await db.insert(users).values([{ id: ownerId }, { id: otherId }]);
    const mediaId = createId();
    await db.insert(medias).values({
      id: mediaId,
      name: MARKER,
      content: Buffer.from(MARKER),
      contentType: "image/png",
      size: Buffer.byteLength(MARKER),
      creatorId: ownerId,
    });

    const anon = mediaRouter.createCaller({ db, deviceType: undefined, session: null });
    let anonCode = "";
    try {
      await anon.getPaginated({ page: 1, pageSize: 10 });
    } catch (e) {
      anonCode = (e as { code?: string }).code ?? String(e);
    }
    log("CONTROL_ANON_GETPAGINATED_CODE", anonCode);
    log("CONTROL_ANON_TRPC_UNAUTHORIZED", anonCode === "UNAUTHORIZED");
    expect(anonCode).toBe("UNAUTHORIZED");

    const other = mediaRouter.createCaller({ db, deviceType: undefined, session: sessionFor(otherId) });
    const otherList = await other.getPaginated({ page: 1, pageSize: 10 });
    log("CONTROL_NONOWNER_GETPAGINATED_TOTAL", otherList.totalCount);
    log("CONTROL_NONOWNER_TRPC_SEES_OWNER_MEDIA", otherList.totalCount > 0);
    expect(otherList.totalCount).toBe(0);

    let deleteCode = "";
    try {
      await other.deleteMedia({ id: mediaId });
    } catch (e) {
      deleteCode = (e as { code?: string }).code ?? String(e);
    }
    log("CONTROL_NONOWNER_DELETE_CODE", deleteCode);
    log("CONTROL_NONOWNER_DELETE_FORBIDDEN", deleteCode === "FORBIDDEN");
    expect(deleteCode).toBe("FORBIDDEN");

    const owner = mediaRouter.createCaller({ db, deviceType: undefined, session: sessionFor(ownerId) });
    const ownerList = await owner.getPaginated({ page: 1, pageSize: 10 });
    log("CONTROL_OWNER_GETPAGINATED_TOTAL", ownerList.totalCount);
    expect(ownerList.totalCount).toBe(1);
  });
});
