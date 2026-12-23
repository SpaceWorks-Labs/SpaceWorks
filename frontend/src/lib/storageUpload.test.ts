import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { uploadToStorage } from "./storageUpload";

afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); vi.restoreAllMocks(); delete window.__TENANT__; });

describe("uploadToStorage (line-web-02-r2 F2)", () => {
  it("sends to a configured storage origin without cookies, cache, redirects or referrer", async () => {
    vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "http://localhost:9000");
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await uploadToStorage("http://localhost:9000/bucket/staging/key?sig=1", { method: "PUT", body: "x" });
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:9000/bucket/staging/key?sig=1",
      expect.objectContaining({ method: "PUT", credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" }));
  });

  it("accepts the storage origin a prebuilt image publishes at runtime", async () => {
    window.__TENANT__ = { storageOrigins: ["https://r2.example.test"] };
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await uploadToStorage("https://r2.example.test/bucket/k", { method: "POST", body: new FormData() });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(["https://evil.test/bucket/k", "javascript:alert(1)", "https://user:pw@r2.example.test/k"])(
    "refuses %s with a translated message and sends nothing", async (url) => {
      window.__TENANT__ = { storageOrigins: ["https://r2.example.test"] };
      const fetchMock = vi.fn();
      vi.stubGlobal("fetch", fetchMock);
      await expect(uploadToStorage(url, { method: "PUT" })).rejects.toThrow("The upload address is unavailable.");
      expect(fetchMock).not.toHaveBeenCalled();
    });
});

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (!["test", "census", "generated", "locales"].includes(name)) walk(path, out);
    } else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(path);
  }
  return out;
}

/** Areas another lane owns (line-web-02-r2 response, "Follow-up for another area"); each should go through uploadToPresigned. */
/** line-web-02-r3 F6: the events uploads that were pending another lane now use `uploadToStorage`. */
const PENDING_OTHER_LANE: Record<string, number> = {};

it("no presigned upload calls fetch directly (decision 2092)", () => {
  const src = join(process.cwd(), "src");
  const direct = /\b(?:fetch|transport)\(\s*[\w.]*(?:presign|upload_url|upload\.url|upload\.upload_url)/gi;
  const found: Record<string, number> = {};
  for (const path of walk(src)) {
    const file = relative(src, path).split(sep).join("/");
    if (file === "features/events/programme/uploadPolicy.ts" || file === "lib/storageUpload.ts") continue;
    const sites = readFileSync(path, "utf8").match(direct)?.length ?? 0;
    if (sites) found[file] = sites;
  }
  // galleryUpload.ts calls an injected `transport` whose default is uploadToStorage (tests pass a fake).
  expect(found).toEqual({ "components/ui/galleryUpload.ts": 2, ...PENDING_OTHER_LANE });
  expect(readFileSync(join(src, "components/ui/galleryUpload.ts"), "utf8")).toContain("transport: StorageTransport = uploadToStorage");
}, 30_000);
