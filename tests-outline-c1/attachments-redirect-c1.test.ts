// @vitest-isolate true
// Agent101 C1 verify (outline/outline @59f2b00): attachments.redirect
// same-team user without document read access. Adapted from
// server/routes/api/attachments/attachments.test.ts (#attachments.redirect).
// Storage follows upstream attachments.test.ts (vi.mock("@server/storage/files"));
// with .env.test FILE_STORAGE=local the signed URL is the app's own
// /api/files.get?sig=... endpoint (LocalStorage), not S3. No object is fetched
// (redirect:"manual"); this proves only the 302 signed-URL issuance.
import {
  buildAttachment,
  buildCollection,
  buildDocument,
  buildUser,
  buildViewer,
} from "@server/test/factories";
import { getTestServer } from "@server/test/support";

vi.mock("@server/storage/files");

const server = getTestServer();

async function setupPrivate() {
  const owner = await buildUser();
  const collection = await buildCollection({
    teamId: owner.teamId,
    userId: owner.id,
    permission: null, // private collection
  });
  const document = await buildDocument({
    teamId: owner.teamId,
    userId: owner.id,
    collectionId: collection.id,
  });
  const attachment = await buildAttachment({
    teamId: owner.teamId,
    userId: owner.id,
    documentId: document.id,
    acl: "private",
  });
  return { owner, collection, document, attachment };
}

describe("agent101 C1 attachments.redirect", () => {
  it("owner (control) gets 302 signed-url redirect", async () => {
    const { owner, attachment } = await setupPrivate();
    const res = await server.post("/api/attachments.redirect", owner, {
      body: { id: attachment.id },
      redirect: "manual",
    });
    const loc = res.headers.get("location") ?? "";
    // eslint-disable-next-line no-console
    console.log(
      `AGENT101|owner_redirect|status=${res.status}|location=${loc}`
    );
    expect(res.status).toEqual(302);
    expect(loc).toContain("/api/files.get?sig=");
  });

  it("attacker same-team member WITHOUT doc read gets 302 (C1 bug cell)", async () => {
    const { owner, document, attachment } = await setupPrivate();
    const attacker = await buildUser({ teamId: owner.teamId });
    // Sanity: attacker has no document read (documents.info must deny).
    const infoRes = await server.post("/api/documents.info", attacker, {
      body: { id: document.id },
    });
    // eslint-disable-next-line no-console
    console.log(
      `AGENT101|attacker_member_documents_info|status=${infoRes.status}`
    );
    expect(infoRes.status).toEqual(403);

    const res = await server.post("/api/attachments.redirect", attacker, {
      body: { id: attachment.id },
      redirect: "manual",
    });
    const loc = res.headers.get("location") ?? "";
    // eslint-disable-next-line no-console
    console.log(
      `AGENT101|attacker_member_redirect|status=${res.status}|location=${loc}`
    );
    // Pre-fix vulnerable behaviour: 302 despite no document read.
    // If the smallest fix (authorize read on parent) lands, this becomes 403.
    expect(res.status).toEqual(302);
    expect(loc).toContain("/api/files.get?sig=");
  });

  it("attacker same-team viewer WITHOUT doc read gets 302 (C1 bug cell)", async () => {
    const { owner, attachment } = await setupPrivate();
    const viewer = await buildViewer({ teamId: owner.teamId });
    const res = await server.post("/api/attachments.redirect", viewer, {
      body: { id: attachment.id },
      redirect: "manual",
    });
    const loc = res.headers.get("location") ?? "";
    // eslint-disable-next-line no-console
    console.log(
      `AGENT101|attacker_viewer_redirect|status=${res.status}|location=${loc}`
    );
    expect(res.status).toEqual(302);
    expect(loc).toContain("/api/files.get?sig=");
  });

  it("attacker attachments.list control is denied/empty", async () => {
    const { owner, document, attachment } = await setupPrivate();
    const attacker = await buildUser({ teamId: owner.teamId });
    const res = await server.post("/api/attachments.list", attacker, {
      body: { documentId: document.id },
    });
    let ids = "";
    if (res.status === 200) {
      const body = await res.json();
      ids = (body.data ?? []).map((a: { id: string }) => a.id).join(",");
    }
    // eslint-disable-next-line no-console
    console.log(
      `AGENT101|attacker_list|status=${res.status}|ids=${ids}`
    );
    // Denied (403 from authorizeParent read) or empty list not containing victim attachment.
    expect(res.status === 403 || (res.status === 200 && !ids.includes(attachment.id))).toBe(true);
  });
});
