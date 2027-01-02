import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { API_V1_URL, staffFetch } from "../../../lib/api/client";
import { ReportExportDialog } from "./ReportExportDialog";

vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));
vi.mock("../../../lib/api/client", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api/client")>(),
  API_V1_URL: "https://api.example.test/api/v1", staffFetch: vi.fn(),
}));
vi.mock("./reportExportDownloadWorker?worker&url", () => ({ default: "/assets/report-worker.js" }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

it("shows an error and retries a prepared download when split-host CSP and browser policy block the form and worker", async () => {
  const path = "/admin/reports/recently-added/export";
  const job = { id: "job-1", status: "ready", failure_code: "", expires_at: "2026-12-14T16:00:00Z" };
  const downloadPath = `${path}/jobs/${job.id}/download`;
  expect(new URL(API_V1_URL).origin).not.toBe(window.location.origin);
  const register = vi.fn().mockRejectedValue(new DOMException("Service workers are blocked", "SecurityError"));
  vi.stubGlobal("showSaveFilePicker", undefined);
  vi.stubGlobal("navigator", { serviceWorker: { register } });
  // CSP form-action 'self' silently blocks a cross-origin form submission.
  const form = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(function (this: HTMLFormElement) {
    expect(new URL(this.action).origin).not.toBe(window.location.origin);
  });
  const save = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    save(this.href, this.download);
  });
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = vi.fn(() => "blob:prepared-report");
    static revokeObjectURL = vi.fn();
  });
  vi.mocked(staffRequest).mockImplementation(async url => url.includes("/estimate?")
    ? { row_count: 1, at_least: false, background_available: true } : { results: [job] });
  const response = vi.fn()
    .mockResolvedValueOnce(Response.json({ code: "storage_unavailable", detail: "Report storage is unavailable." }, { status: 503 }))
    .mockResolvedValueOnce(new Response("product\nDrill", { headers: { "Content-Type": "text/csv" } }));
  vi.mocked(staffFetch).mockImplementation(url => url === `${downloadPath}-ticket`
    ? Promise.resolve(Response.json({ ticket: "valid-ticket" })) : response());

  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <ReportExportDialog selection={{ path, query: "format=csv", filename: "report.csv", title: "Recently added", format: "csv" }}
      onClose={vi.fn()} />
  </QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Report storage is unavailable.");
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(save).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Download started")).toHaveAttribute("role", "status");
  expect(screen.queryByText(/^(Done|File saved)$/)).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(register).toHaveBeenCalledTimes(2);
  expect(form).not.toHaveBeenCalled();
  expect(staffFetch).toHaveBeenCalledTimes(2);
  expect(staffFetch).toHaveBeenNthCalledWith(1, downloadPath, {});
  expect(staffFetch).toHaveBeenNthCalledWith(2, downloadPath, {});
  expect(save).toHaveBeenCalledExactlyOnceWith("blob:prepared-report", "report.csv");
});
