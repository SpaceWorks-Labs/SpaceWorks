// line-web-02 round 2, P4-F1: a resumable upload session is keyed by team, file fingerprint, name and upload spec.
import { File as NodeFile } from "node:buffer";
import { webcrypto } from "node:crypto";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { clearUploadSessions, uploadProjectFile } from "../../features/events/hackathonSubmissions/upload";
import type { SubmissionScope, UploadSpec } from "../../features/events/hackathonSubmissions/types";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn() }));

const scope: SubmissionScope = { accountId: 18, makerspaceId: 9, eventId: 42, teamId: 7 };
const spec: UploadSpec = { group: "fab-3dprint", subtype: "auto" };
const file = (content: string, name = "project.stl") => new NodeFile([content], name, { lastModified: 1 }) as unknown as File;
let creates = 0, statusReads = 0;

beforeEach(() => {
  vi.clearAllMocks(); clearUploadSessions(); creates = 0; statusReads = 0; vi.stubGlobal("crypto", webcrypto);
  vi.mocked(memberRequest).mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/assets/") && init?.method === "POST") {
      creates += 1;
      return { asset_id: 300 + creates, version: 1, generation: 1, state: "uploading", event_id: 42,
        upload: { method: "MULTIPART", part_size: 5 * 1024 ** 2, part_count: 1 } };
    }
    if (path.endsWith("/resume/")) return { method: "MULTIPART", part_size: 5 * 1024 ** 2, part_count: 1 };
    if (/\/assets\/\d+\/$/.test(path)) { statusReads += 1; return { state: "uploading" }; }
    throw new Error("network down"); // the part request: every attempt is interrupted, so the session stays
  });
});

const attempt = (f: File, s: SubmissionScope = scope, u: UploadSpec = spec) =>
  uploadProjectFile({ file: f, spec: u, scope: s, allowedOrigins: [], signal: new AbortController().signal, progress: vi.fn() }).catch(() => undefined);

it("P4-F1 resumes the same team, file, name and spec instead of creating a second asset", async () => {
  await attempt(file("maker bytes"));
  expect(creates).toBe(1);
  await attempt(file("maker bytes"));
  expect(creates).toBe(1);
  expect(statusReads).toBe(1);
});

it.each([
  ["another team", () => attempt(file("maker bytes"), { ...scope, teamId: 8 })],
  ["a different file name", () => attempt(file("maker bytes", "other.stl"))],
  ["different bytes", () => attempt(file("other bytes!"))],
  ["another upload spec", () => attempt(file("maker bytes"), scope, { group: "fab-laser", subtype: "auto" })],
])("P4-F1 starts a new asset for %s", async (_label, other) => {
  await attempt(file("maker bytes"));
  await other();
  expect(creates).toBe(2);
  expect(statusReads).toBe(0);
});
