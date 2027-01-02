import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberAccountExports } from "../MemberAccountExports";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/member/makerspaces/7/account/exports";
const downloadPath = `${path}/ready/download`;
const row = (id: string, status: string, expires = "2999-01-01T00:00:00Z") => ({
  id, status, expires_at: expires, created_at: "2026-10-01T00:00:00Z", failure_detail: "Could not prepare your records.",
});
const ready = row("ready", "available");
const page = (...results: (ReturnType<typeof row> & { failure_code?: string })[]) => ({ count: results.length, next: null, previous: null, results });

it("requests an export once and refreshes its status", async () => {
  let finish!: () => void;
  let created = false;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return created ? page(ready) : page();
    await new Promise<void>(resolve => { finish = resolve; });
    created = true;
    return ready;
  });
  const client = show(<MemberAccountExports makerspaceId={7} />);
  const button = screen.getByRole("button", { name: "Request data export" });
  fireEvent.click(button);
  await waitFor(() => expect(button).toBeDisabled());
  fireEvent.click(button);
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[path, { method: "POST" }]]);
  finish();
  expect(await screen.findByText("Ready")).toBeVisible();
  expect(client.getQueryData(["member", "account", 7, "exports", 1])).toEqual(page(ready));
});

it("shows queued, preparing and failed exports and hides unavailable download controls", async () => {
  request.mockResolvedValue(page(row("queued", "pending"), row("working", "running"),
    row("failed", "failed"), row("expired", "available", "2000-01-01T00:00:00Z")));
  show(<MemberAccountExports makerspaceId={7} />);
  expect(await screen.findByText("Queued")).toBeVisible();
  expect(screen.getByText("Preparing")).toBeVisible();
  expect(screen.getByText("Failed")).toBeVisible();
  expect(screen.getByText("Could not prepare your records.")).toBeVisible();
  expect(screen.getByText("Expired")).toBeVisible();
  expect(screen.queryByText("Ready")).toBeNull();
  expect(screen.getByText("This file is no longer available. Request a new export.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Prepare download link" })).toBeNull();
});

it("maps known and unknown failure codes without displaying the server's detail", async () => {
  request.mockResolvedValue(page(
    { ...row("timed-out", "failed"), failure_code: "deadline_exceeded", failure_detail: "Worker timed out" },
    { ...row("unknown", "failed"), failure_code: "future_code", failure_detail: "Unknown provider error" },
  ));
  show(<MemberAccountExports makerspaceId={7} />);
  expect(await screen.findByText("This export took too long. Request a new export to try again.")).toBeVisible();
  expect(screen.getByText("Could not prepare your records.")).toBeVisible();
  expect(screen.queryByText("Worker timed out")).toBeNull();
  expect(screen.queryByText("Unknown provider error")).toBeNull();
});

it("retries unavailable download storage and opens the private link", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return page(ready);
    if (++attempts === 1) throw new StructuredApiError(503, { code: "storage_unavailable", detail: "Export storage is temporarily unavailable." });
    return { url: "https://files.example.test/export.zip", expires_at: "2999-01-01T00:00:00Z" };
  });
  show(<MemberAccountExports makerspaceId={7} />);
  fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByText("Export storage is temporarily unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("link", { name: "Download ZIP" })).toHaveAttribute("href", "https://files.example.test/export.zip");
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
    [downloadPath, { method: "POST" }], [downloadPath, { method: "POST" }],
  ]);
});

it("does not retry a concealed export download or offer a link", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return page(ready);
  });
  show(<MemberAccountExports makerspaceId={7} />);
  fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Download ZIP" })).toBeNull();
});

it("shows the daily export limit without a Retry button", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(429, { code: "throttled", detail: "A personal export was already requested in the last day." });
    return page();
  });
  show(<MemberAccountExports makerspaceId={7} />);
  fireEvent.click(screen.getByRole("button", { name: "Request data export" }));
  expect(await screen.findByText("A personal export was already requested in the last day.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[path, { method: "POST" }]]);
});

it("explains an export that expired after the list loaded", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(400, { detail: "This export is not available for download." });
    return page(ready);
  });
  show(<MemberAccountExports makerspaceId={7} />);
  fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByText("This export is not available for download.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Download ZIP" })).toBeNull();
});

it("shows the export membership requirement without Retry", async () => {
  request.mockRejectedValue(new StructuredApiError(403, { code: "membership_required", detail: "An active membership is required." }));
  show(<MemberAccountExports makerspaceId={7} />);
  expect(await screen.findByText("An active membership is required.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Prepare download link" })).toBeNull();
});

it("says that no export exists yet", async () => {
  request.mockResolvedValue(page());
  show(<MemberAccountExports makerspaceId={7} />);
  expect(await screen.findByText("No data exports yet.")).toBeVisible();
});
