/** line-web-04a P1-F2 (path segments encoded) and P1-F4 (one failed upload stops the other workers). */
import { afterEach, expect, it, vi } from "vitest";
import { cacheTenantPublishableKey } from "../../lib/api";
import { uploadPrintFilesBounded, type PublicPrintUploadItem } from "./PublicPrintUploads";
import { fetchPrintQueues, fetchPrintStatus } from "./publicApi";

afterEach(() => vi.restoreAllMocks());

it("encodes the status token and the space slug as single path segments", async () => {
  cacheTenantPublishableKey("forge", "test-key");
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify([]), { status: 200 }));
  await fetchPrintStatus("../../makerspaces/x/availability");
  await fetchPrintQueues("forge");
  const urls = fetchMock.mock.calls.map(([url]) => String(url));
  expect(urls[0]).toContain("/requests/..%2F..%2Fmakerspaces%2Fx%2Favailability/status");
  expect(urls[0]).not.toContain("/makerspaces/x/availability");
});

it("stops taking new files once one upload fails", async () => {
  const items: PublicPrintUploadItem[] = ["a", "b", "c"].map(name => ({ file: new File(["x"], `${name}.stl`), kind: "stl" }));
  const uploadOne = vi.fn(async (item: PublicPrintUploadItem) => {
    if (item.file.name === "b.stl") throw new Error("storage refused");
    return 1;
  });
  await expect(uploadPrintFilesBounded(items, uploadOne, () => undefined, 1)).rejects.toThrow("storage refused");
  expect(uploadOne.mock.calls.map(([item]) => item.file.name)).toEqual(["a.stl", "b.stl"]);
});
