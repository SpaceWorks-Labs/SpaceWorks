import { afterEach, describe, expect, it, vi } from "vitest";
import {
  deploymentDownloadOrigins, requireUrl, safeAppRedirect, safeDecodeURIComponent, safeDownloadOrExternalUrl, safeExternalUrl, safeStorageUrl,
} from "./urlSafety";

it("preserves a malformed fragment and decodes a valid fragment", () => {
  expect(safeDecodeURIComponent("%E0%A4%A")).toBe("%E0%A4%A");
  expect(safeDecodeURIComponent("power%20tools")).toBe("power tools");
});

it("allows secure checkout addresses without embedded credentials", () => {
  expect(safeExternalUrl("https://payments.test/checkout")).toBe("https://payments.test/checkout");
  expect(safeExternalUrl("http://payments.test/checkout")).toBeNull();
  expect(safeExternalUrl("https://name@payments.test/checkout")).toBeNull();
  expect(safeExternalUrl("https://other.test/checkout", { allow: ["payments.test"] })).toBeNull();
});

describe("line-web-02-r2 F1/F3 navigation helpers", () => {
  afterEach(() => vi.unstubAllEnvs());

  it.each(["javascript:alert(1)", "data:text/html,<script>alert(1)</script>", "vbscript:msgbox", " javascript:alert(1)"])(
    "every helper refuses %s", (value) => {
      vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "http://localhost:9000");
      expect(safeExternalUrl(value)).toBeNull();
      expect(safeStorageUrl(value)).toBeNull();
      expect(safeDownloadOrExternalUrl(value)).toBeNull();
      expect(safeAppRedirect(value)).toBeNull();
    });

  it("follows only this deployment's storage and API origins for signed downloads", () => {
    const origins = ["http://localhost:9000", "https://storage.example.test", "http://api.example.test"];
    expect(safeStorageUrl("http://localhost:9000/bucket/r.pdf?sig=1", origins)).toBe("http://localhost:9000/bucket/r.pdf?sig=1");
    expect(safeStorageUrl("https://storage.example.test/r.pdf", origins)).toBe("https://storage.example.test/r.pdf");
    expect(safeStorageUrl("https://evil.test/r.pdf", origins)).toBeNull();
    expect(safeStorageUrl("https://user:pw@storage.example.test/r.pdf", origins)).toBeNull();
    // A relative link resolves to this site, which is always allowed.
    expect(safeStorageUrl("/api/v1/backups/1/download", [globalThis.location.origin])).toBe(`${globalThis.location.origin}/api/v1/backups/1/download`);
  });

  it("reads the default storage origins from the upload allow-list and the API origin", () => {
    vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "http://localhost:9000");
    expect(deploymentDownloadOrigins()).toEqual(expect.arrayContaining([globalThis.location.origin, "http://localhost:9000"]));
    expect(safeStorageUrl("http://localhost:9000/r.pdf")).toBe("http://localhost:9000/r.pdf");
    expect(safeStorageUrl("https://storage.other.test/r.pdf")).toBeNull();
  });

  it("refuses plain http to a non-loopback storage host from an https page", () => {
    const location = globalThis.location;
    vi.stubGlobal("location", { ...location, origin: "https://app.example.test", protocol: "https:" });
    try {
      expect(safeStorageUrl("http://storage.lan:9000/r.pdf", ["http://storage.lan:9000"])).toBeNull();
      expect(safeStorageUrl("http://localhost:9000/r.pdf", ["http://localhost:9000"])).toBe("http://localhost:9000/r.pdf");
    } finally { vi.unstubAllGlobals(); }
  });

  it("wallet passes accept Google's https link or a deployment file", () => {
    expect(safeDownloadOrExternalUrl("https://pay.google.com/gp/v/save/abc")).toBe("https://pay.google.com/gp/v/save/abc");
    expect(safeDownloadOrExternalUrl("http://pay.example.test/save")).toBeNull();
  });

  it("app redirects keep native custom schemes and loopback but refuse credentials", () => {
    expect(safeAppRedirect("com.example.app:/oauth/callback?code=1")).toBe("com.example.app:/oauth/callback?code=1");
    expect(safeAppRedirect("http://127.0.0.1:8123/cb?code=1")).toBe("http://127.0.0.1:8123/cb?code=1");
    expect(safeAppRedirect("https://user:pw@client.test/cb")).toBeNull();
    expect(safeAppRedirect("not a url")).toBeNull();
  });

  it("requireUrl throws the translated refusal for a refused address", () => {
    expect(requireUrl("https://ok.test/", "refused")).toBe("https://ok.test/");
    expect(() => requireUrl(null, "refused")).toThrow("refused");
  });
});
