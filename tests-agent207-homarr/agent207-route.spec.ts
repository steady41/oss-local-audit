// @vitest-environment node
// Agent207: GET/HEAD /api/user-medias/[id] handler-level anon check.
// Mirrors upstream apps/nextjs/src/app/api/user-medias/[id]/route.spec.ts mocking.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, test, vi } from "vitest";

const MARKER = "ZZMARKER207-secret-media-bytes";
const MEDIA_ID = "agent207mediaid0000000000";
const CONTENT = Buffer.from(MARKER);

const routeMocks = vi.hoisted(() => ({
  findFirst: vi.fn(),
  eq: vi.fn((_column: unknown, value: unknown) => value),
}));

vi.mock("@homarr/db", () => ({
  db: { query: { medias: { findFirst: routeMocks.findFirst } } },
  eq: routeMocks.eq,
}));
vi.mock("@homarr/db/schema", () => ({ medias: { id: "id" } }));

import { GET, HEAD } from "./route";

const log = (name: string, value: unknown) => console.log(`AGENT207_${name}=${String(value)}`);

describe("agent207 GET/HEAD /api/user-medias/[id] unauthenticated", () => {
  beforeEach(() => {
    routeMocks.findFirst.mockReset();
    routeMocks.eq.mockClear();
    routeMocks.findFirst.mockImplementation(async (args: { where?: unknown }) =>
      args.where === MEDIA_ID
        ? { content: CONTENT, contentType: "image/png", size: CONTENT.length }
        : undefined,
    );
  });

  test("anon GET (no cookie/header at all) returns marker bytes by cuid2 id only", async () => {
    const request = new NextRequest(`http://localhost/api/user-medias/${MEDIA_ID}`);
    const response = await GET(request, { params: Promise.resolve({ id: MEDIA_ID }) });
    const body = Buffer.from(await response.arrayBuffer());
    const hasMarker = body.includes(MARKER);
    log("GET_ANON_STATUS", response.status);
    log("GET_ANON_HAS_MARKER", hasMarker);
    log("GET_ANON_ONLY_ID_LOOKUP", routeMocks.eq.mock.calls.every((c) => c[1] === MEDIA_ID));
    expect(response.status).toBe(200);
    expect(hasMarker).toBe(true);
  });

  test("anon HEAD returns 200 + Content-Length for marker row, no auth", async () => {
    const request = new NextRequest(`http://localhost/api/user-medias/${MEDIA_ID}`, { method: "HEAD" });
    const response = await HEAD(request, { params: Promise.resolve({ id: MEDIA_ID }) });
    const body = await response.text();
    log("HEAD_ANON_STATUS", response.status);
    log("HEAD_ANON_CONTENT_LENGTH_IS_MARKER_LEN", response.headers.get("Content-Length") === String(CONTENT.length));
    log("HEAD_ANON_BODY_EMPTY", body === "");
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Length")).toBe(String(CONTENT.length));
    expect(body).toBe("");
  });

  test("authenticated non-owner GET (cookie present, handler takes no session) same marker", async () => {
    const request = new NextRequest(`http://localhost/api/user-medias/${MEDIA_ID}`, {
      headers: { cookie: "authjs.session-token=fake-nonowner-session-not-validated-by-handler" },
    });
    const response = await GET(request, { params: Promise.resolve({ id: MEDIA_ID }) });
    const hasMarker = (await response.text()).includes(MARKER);
    log("GET_AUTH_NONOWNER_STATUS", response.status);
    log("GET_AUTH_NONOWNER_HAS_MARKER", hasMarker);
    expect(response.status).toBe(200);
    expect(hasMarker).toBe(true);
  });
});
