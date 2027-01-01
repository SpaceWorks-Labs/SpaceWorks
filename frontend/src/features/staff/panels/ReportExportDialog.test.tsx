import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StructuredApiError, staffRequest } from "../../../lib/api";
import { ReportExportDialog } from "./ReportExportDialog";
import { savePreparedReport } from "./reportExportDownload";

vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));
vi.mock("./reportExportDownload", () => ({ savePreparedReport: vi.fn() }));

it("shows the estimate before queueing and downloads only after the job is ready", async () => {
  const path = "/admin/makerspace/1/reports/audit-trail/export";
  const job = { id: "job-1", status: "queued", failure_code: "", expires_at: "2026-12-14T16:00:00Z" };
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (url.includes("/estimate?")) return { row_count: 1000, at_least: true, background_available: true };
    if (url.endsWith("/job-1")) return { ...job, status: "ready" };
    return options?.method === "POST" ? job : { results: [] };
  });
  vi.mocked(savePreparedReport).mockResolvedValue("saved");
  render(<QueryClientProvider client={new QueryClient()}>
    <ReportExportDialog selection={{ path, query: "format=csv", filename: "audit-trail.csv", title: "Audit trail", format: "csv" }}
      onClose={vi.fn()} />
  </QueryClientProvider>);
  expect(await screen.findByText("Estimated rows: at least 1,000.")).toBeVisible();
  expect(staffRequest).not.toHaveBeenCalledWith(expect.anything(), { method: "POST" });
  expect(savePreparedReport).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button", { name: "Prepare CSV in background" }));
  fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
  await waitFor(() => expect(savePreparedReport).toHaveBeenCalledWith(`${path}/jobs/job-1/download`, "audit-trail.csv"));
  expect(await screen.findByText("File saved")).toHaveAttribute("role", "status");
});

const path = "/admin/makerspace/1/reports/audit-trail/export";
const job = { id: "job-1", status: "queued", failure_code: "", expires_at: "2026-12-14T16:00:00Z" };
const EXPIRED = "This export has expired. Prepare a new one.";

/** The dialog opens on one existing job; a new one is ready at once. */
function openOn(existing: typeof job, progress: () => unknown) {
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (url.includes("/estimate?")) return { row_count: 5, at_least: false, background_available: true };
    if (url.endsWith("/job-1")) return progress();
    if (url.endsWith("/job-2")) return { ...job, id: "job-2", status: "ready" };
    return options?.method === "POST" ? { ...job, id: "job-2" } : { results: [existing] };
  });
  render(<QueryClientProvider client={new QueryClient()}>
    <ReportExportDialog selection={{ path, query: "format=csv", filename: "audit-trail.csv", title: "Audit trail", format: "csv" }}
      onClose={vi.fn()} />
  </QueryClientProvider>);
}

async function prepareNew() {
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Prepare CSV in background" }));
  expect(await screen.findByRole("button", { name: "Download CSV" })).toBeEnabled();
  expect(screen.queryByText(EXPIRED)).toBeNull();
  expect(screen.queryByText("Not found.")).toBeNull();
}

it("says that a waiting export expired and offers a new one", async () => {
  openOn(job, () => { throw new StructuredApiError(404, { detail: "Not found." }); });
  expect(await screen.findByText(EXPIRED)).toBeVisible();
  await prepareNew();
});

it("says that a finished export expired and offers a new one", async () => {
  vi.mocked(savePreparedReport).mockRejectedValueOnce(new StructuredApiError(404, { detail: "Not found." }));
  openOn({ ...job, status: "ready" }, () => job);
  fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
  expect(await screen.findByText(EXPIRED)).toBeVisible();
  await prepareNew();
});

it("keeps the sentence of an export that really failed", async () => {
  openOn(job, () => ({ ...job, status: "failed", failure_code: "report_export_failed" }));
  expect(await screen.findByText("The export could not be prepared.")).toBeVisible();
  expect(screen.queryByText(EXPIRED)).toBeNull();
});
