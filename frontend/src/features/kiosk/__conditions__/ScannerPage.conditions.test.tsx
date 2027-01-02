import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { ScannerPage } from "../ScannerPage";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: ({ onScan }: { onScan: (value: string) => void }) =>
  <button onClick={() => onScan("qr:camera")}>Read camera label</button> }));
const request = vi.mocked(staffRequest);
const target = { target: { name: "Tool" }, allowed_actions: [] };
const options = { method: "POST", body: JSON.stringify({ payload: "qr:camera" }) };
beforeEach(() => { request.mockReset(); });

function show() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><ScannerPage /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Start scanning" }));
  return { client, camera: screen.getByRole("button", { name: "Read camera label" }) };
}

it("records only one scan when the camera delivers two events before the request settles", async () => {
  let finish!: (value: typeof target) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { camera, client } = show();
  act(() => { fireEvent.click(camera); fireEvent.click(camera); });
  await waitFor(() => expect(screen.getByRole("button", { name: "Finding…" })).toBeDisabled());
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/qr/resolve", options, "person");
  finish(target);
  expect(await screen.findByRole("heading", { name: "Tool" })).toBeVisible();
  expect(screen.getByText("No actions are available for this label.")).toBeVisible();
  expect(client.getQueryCache().getAll()).toEqual([]);
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "scanner is turned off for this makerspace.", "scanner is turned off for this makerspace."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [400, "invalid", "Enter a valid label.", "Enter a valid label."],
] as const)("shows the %s %s scan refusal and offers the next scan", async (status, code, detail, message) => {
  request.mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const { camera, client } = show();
  fireEvent.click(camera);
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Next scan" }));
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/qr/resolve", options, "person");
});

it("resends the same payload when staff retry a server outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Scanner unavailable." })).mockResolvedValueOnce(target);
  const { camera, client } = show();
  fireEvent.click(camera);
  expect(await screen.findByText("Scanner unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Tool" })).toBeVisible();
  expect(request.mock.calls).toEqual([["/admin/qr/resolve", options, "person"], ["/admin/qr/resolve", options, "person"]]);
});
