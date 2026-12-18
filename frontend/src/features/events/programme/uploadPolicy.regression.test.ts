import { afterEach, expect, it, vi } from "vitest";
import { PresignedDestinationError, uploadToPresigned } from "./uploadPolicy";

afterEach(() => vi.unstubAllGlobals());

it("checks the storage origin before sending the body and refuses redirects", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetch);
  const allow = ["https://storage.test"];
  const body = new Blob(["file"]);
  await expect(uploadToPresigned("https://other.test/upload", { method: "PUT", body }, allow)).rejects.toBeInstanceOf(PresignedDestinationError);
  expect(fetch).not.toHaveBeenCalled();
  await uploadToPresigned("https://storage.test/upload", { method: "PUT", body }, allow);
  expect(fetch).toHaveBeenCalledExactlyOnceWith("https://storage.test/upload", {
    method: "PUT", body, redirect: "error", credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer",
  });
});
