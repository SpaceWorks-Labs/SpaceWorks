import { afterEach, expect, it, vi } from "vitest";

import { staffFetch } from "../../../lib/api/client";
import { savePreparedReport } from "./reportExportDownload";

vi.mock("../../../lib/api/client", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api/client")>(), staffFetch: vi.fn(),
}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it.each([
  ["missing picker", undefined],
  ["blocked picker", () => Promise.reject(new DOMException("File picker is blocked", "SecurityError"))],
  ["missing writer", () => Promise.resolve({})],
])("uses an authenticated file fetch with %s and retries a storage outage", async (_, picker) => {
  vi.stubGlobal("showSaveFilePicker", picker);
  const path = "/admin/reports/recently-added/export/jobs/job-id/download";
  const objectUrl = vi.fn(() => "blob:report");
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = objectUrl;
    static revokeObjectURL = vi.fn();
  });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.mocked(staffFetch)
    .mockResolvedValueOnce(Response.json({ code: "storage_unavailable" }, { status: 503 }))
    .mockResolvedValueOnce(new Response("Tool\nDrill"));

  await expect(savePreparedReport(path, "report.csv")).rejects.toMatchObject({
    status: 503, code: "storage_unavailable",
  });
  expect(click).not.toHaveBeenCalled();
  await savePreparedReport(path, "report.csv");
  expect(staffFetch).toHaveBeenNthCalledWith(1, path, {});
  expect(staffFetch).toHaveBeenNthCalledWith(2, path, {});
  expect(objectUrl).toHaveBeenCalledOnce();
  expect(click).toHaveBeenCalledOnce();
});

it("pipes the prepared response to an available file writer", async () => {
  const bytes = new TextEncoder().encode("product,quantity\nDrill,2");
  const write = vi.fn();
  const createWritable = vi.fn().mockResolvedValue(new WritableStream({ write }));
  const picker = vi.fn().mockResolvedValue({ createWritable });
  vi.stubGlobal("showSaveFilePicker", picker);
  vi.mocked(staffFetch).mockResolvedValue(new Response(bytes));
  const path = "/admin/reports/recently-added/export/jobs/job-id/download";

  await savePreparedReport(path, "report.csv");

  expect(picker).toHaveBeenCalledWith({ suggestedName: "report.csv" });
  expect(staffFetch).toHaveBeenCalledWith(path);
  expect(write).toHaveBeenCalledWith(bytes, expect.anything());
});
