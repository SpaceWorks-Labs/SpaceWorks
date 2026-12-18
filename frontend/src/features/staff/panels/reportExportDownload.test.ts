import { afterEach, expect, it, vi } from "vitest";

import { staffFetch } from "../../../lib/api/client";
import { savePreparedReport } from "./reportExportDownload";

vi.mock("../../../lib/api/client", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api/client")>(),
  API_V1_URL: "https://api.example.test/api/v1", staffFetch: vi.fn(),
}));
vi.mock("./reportExportDownloadWorker?worker&url", () => ({ default: "/assets/report-worker.js" }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it.each([
  ["missing picker", undefined],
  ["blocked picker", () => Promise.reject(new DOMException("File picker is blocked", "SecurityError"))],
  ["missing writer", () => Promise.resolve({})],
])("streams a same-origin attachment with %s on a split host and retries a storage outage", async (_, picker) => {
  vi.stubGlobal("showSaveFilePicker", picker);
  const path = "/admin/reports/recently-added/export/jobs/job-id/download";
  const objectUrl = vi.fn(() => "blob:report");
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = objectUrl;
    static revokeObjectURL = vi.fn();
  });
  const navigations: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    navigations.push(this.href);
  });
  const replies = [{ status: 503, body: { code: "storage_unavailable" } }, { status: 200 }];
  const postMessage = vi.fn((_data, [port]) => port.onmessage({ data: replies.shift() }));
  const register = vi.fn().mockResolvedValue({
    active: { state: "activated", addEventListener: vi.fn(), removeEventListener: vi.fn(), postMessage },
  });
  vi.stubGlobal("navigator", { serviceWorker: { register } });
  vi.stubGlobal("MessageChannel", class {
    port1 = { onmessage: vi.fn(), close: vi.fn() };
    port2 = this.port1;
  });
  vi.mocked(staffFetch)
    .mockResolvedValueOnce(Response.json({ ticket: "issued-first" }))
    .mockResolvedValueOnce(Response.json({ ticket: "issued-on-retry" }));

  await expect(savePreparedReport(path, "report.csv")).rejects.toMatchObject({
    status: 503, code: "storage_unavailable",
  });
  expect(click).not.toHaveBeenCalled();
  await expect(savePreparedReport(path, "report.csv")).resolves.toBe("started");
  expect(staffFetch).toHaveBeenNthCalledWith(1, `${path}-ticket`, { method: "POST" }, false, expect.anything());
  expect(staffFetch).toHaveBeenNthCalledWith(2, `${path}-ticket`, { method: "POST" }, false, expect.anything());
  expect(postMessage).toHaveBeenNthCalledWith(2, {
    action: `https://api.example.test/api/v1${path}`,
    attachment: navigations[0], ticket: "issued-on-retry", filename: "report.csv",
  }, expect.any(Array));
  expect(new URL(navigations[0]).origin).toBe(window.location.origin);
  expect(new URL(navigations[0]).pathname).toMatch(/^\/assets\/report-attachment\/[0-9a-f-]+$/);
  expect(objectUrl).not.toHaveBeenCalled();
  expect(click).toHaveBeenCalledOnce();
});

it("reports the file saved after the native writer closes", async () => {
  const bytes = new TextEncoder().encode("product,quantity\nDrill,2");
  const write = vi.fn();
  let finishClose!: () => void;
  const close = vi.fn(() => new Promise<void>(resolve => { finishClose = resolve; }));
  const createWritable = vi.fn().mockResolvedValue(new WritableStream({ write, close }));
  const picker = vi.fn().mockResolvedValue({ createWritable });
  vi.stubGlobal("showSaveFilePicker", picker);
  vi.mocked(staffFetch).mockResolvedValue(new Response(bytes));
  const path = "/admin/reports/recently-added/export/jobs/job-id/download";

  const completed = vi.fn();
  const download = savePreparedReport(path, "report.csv").then(completed);
  await vi.waitFor(() => expect(close).toHaveBeenCalledOnce());
  expect(completed).not.toHaveBeenCalled();
  finishClose();
  await download;

  expect(completed).toHaveBeenCalledExactlyOnceWith("saved");
  expect(picker).toHaveBeenCalledWith({ suggestedName: "report.csv" });
  expect(staffFetch).toHaveBeenCalledWith(path);
  expect(write).toHaveBeenCalledWith(bytes, expect.anything());
});
