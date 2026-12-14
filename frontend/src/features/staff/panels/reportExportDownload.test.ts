import { afterEach, expect, it, vi } from "vitest";

import { staffFetch } from "../../../lib/api/client";
import { staffRequest } from "../../../lib/api/requests";
import { savePreparedReport } from "./reportExportDownload";

vi.mock("../../../lib/api/client", () => ({ API_V1_URL: "https://api.example.test/api/v1", staffFetch: vi.fn() }));
vi.mock("../../../lib/api/requests", () => ({ staffRequest: vi.fn() }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  document.querySelector('iframe[name="spaceworks-report-download"]')?.remove();
});

it.each([
  ["missing picker", undefined],
  ["blocked picker", () => Promise.reject(new DOMException("File picker is blocked", "SecurityError"))],
  ["missing writer", () => Promise.resolve({})],
])("uses a server attachment with %s", async (_, picker) => {
  vi.stubGlobal("showSaveFilePicker", picker);
  const path = "/admin/reports/recently-added/export/jobs/job-id/download";
  vi.mocked(staffRequest).mockResolvedValue({ ticket: "one-use-ticket" });
  const submit = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(function (this: HTMLFormElement) {
    expect(this.method).toBe("post");
    expect(this.action).toBe(`https://api.example.test/api/v1${path}`);
    expect(document.querySelector(`iframe[name="${this.target}"]`)).toBeInTheDocument();
    expect(new FormData(this).get("ticket")).toBe("one-use-ticket");
  });

  await savePreparedReport(path, "report.csv");

  expect(staffRequest).toHaveBeenCalledWith(`${path}-ticket`, { method: "POST" });
  expect(submit).toHaveBeenCalledOnce();
  expect(staffFetch).not.toHaveBeenCalled();
  expect(document.querySelector('input[name="ticket"]')).toBeNull();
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
