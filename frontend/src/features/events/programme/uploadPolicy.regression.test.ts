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

it("accepts the runtime storage origin of a prebuilt image with no build-time origins (line-web-02-r3 F7)", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("__TENANT__", { storageOrigins: ["https://r2.example"] });
  await uploadToPresigned("https://r2.example/x", { method: "PUT", body: new Blob(["file"]) });
  expect(fetch).toHaveBeenCalledOnce();
  await expect(uploadToPresigned("https://elsewhere.example/x", { method: "PUT" })).rejects.toBeInstanceOf(PresignedDestinationError);
});
