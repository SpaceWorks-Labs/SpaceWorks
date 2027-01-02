import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { CardJobList, useStartCardJob, type CardJob } from "../cardJobs";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/member-card-jobs";
const key = ["card-jobs", path];
const queued: CardJob = { id: 7, kind: "zip", scope: "member_cards", scope_id: 3, state: "queued", total: 10, done: 0,
  failed: 0, progress: 0, error_code: "", download_ready: false, result_expires_at: null,
  created_at: "2026-11-12T00:00:00Z", started_at: null, finished_at: null };

it("queues the selected bulk job and invalidates its scoped list", async () => {
  request.mockResolvedValue(queued);
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useStartCardJob(path), { wrapper });
  const body = { kind: "zip", card_ids: [9, 10] };
  await expect(result.current.mutateAsync(body)).resolves.toEqual(queued);
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify(body) });
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: key });
});

it("asks before stopping a queued card job and Cancel leaves it queued", async () => {
  request.mockResolvedValueOnce([queued]).mockResolvedValueOnce({ ...queued, state: "cancelled" })
    .mockResolvedValueOnce([{ ...queued, state: "cancelled" }]);
  const { invalidate } = mount(<CardJobList listPath={path} />);
  const stop = await screen.findByRole("button", { name: "Cancel" });
  fireEvent.click(stop);
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  const dialog = screen.getByRole("dialog", { name: "Cancel this card job?" });
  expect(dialog).toHaveAccessibleDescription("This stops the remaining work. You can start a new job, but you can't resume this one.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep job" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  fireEvent.click(stop);
  fireEvent.click(within(screen.getByRole("dialog", { name: "Cancel this card job?" })).getByRole("button", { name: "Cancel job" }));
  expect(await screen.findByText("Cancelled · 0 of 10 cards made")).toBeVisible();
  expect(request).toHaveBeenCalledWith("/admin/card-jobs/7/cancel", { method: "POST" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
});

it.each([
  ["succeeded", "Ready"], ["failed", "Failed"], ["cancelled", "Cancelled"],
] as const)("offers no cancel on a %s job", async (state, label) => {
  request.mockResolvedValue([{ ...queued, state, download_ready: state === "succeeded" }]);
  mount(<CardJobList listPath={path} />);
  expect(await screen.findByText(`${label} · 0 of 10 cards made`)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
  expect(screen.queryAllByRole("button", { name: "Download" })).toHaveLength(state === "succeeded" ? 1 : 0);
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("reports a concealed 404 when a ready job link can no longer be opened", async () => {
  request.mockResolvedValueOnce([{ ...queued, state: "succeeded", download_ready: true }])
    .mockRejectedValueOnce(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const { client } = mount(<CardJobList listPath={path} />);
  fireEvent.click(await screen.findByRole("button", { name: "Download" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code: "not_found" });
  expect(request).toHaveBeenLastCalledWith("/admin/card-jobs/7/result");
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
});

it("retries a jobs outage, then renders programme invitation jobs by name", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "The jobs list is unavailable." }))
    .mockResolvedValueOnce([{ ...queued, kind: "programme_invites", state: "succeeded" }]);
  const { client } = mount(<CardJobList listPath={path} />);
  expect(await screen.findByText("The jobs list is unavailable.")).toBeVisible();
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await within(await screen.findByRole("list", { name: "Card jobs" })).findByText("Send programme invitations")).toBeVisible();
});

it("guards a pending job download and shows a refusal without Retry", async () => {
  const { waitFor } = await import("@testing-library/react");
  let rejectResult!: (error: unknown) => void;
  request.mockResolvedValueOnce([{ ...queued, state: "succeeded", download_ready: true }])
    .mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectResult = reject; }));
  const { client } = mount(<CardJobList listPath={path} />);
  const download = await screen.findByRole("button", { name: "Download" });
  fireEvent.click(download);
  await waitFor(() => expect(download).toBeDisabled());
  fireEvent.click(download);
  expect(request.mock.calls.filter(([url]) => url === "/admin/card-jobs/7/result")).toEqual([["/admin/card-jobs/7/result"]]);
  rejectResult(new StructuredApiError(403, { code: "permission_denied", detail: "You cannot download this job." }));
  expect(await screen.findByText("You cannot download this job.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("says which invitations were sent, not sent and not confirmed", async () => {
  request.mockResolvedValue([{ ...queued, kind: "programme_invites", state: "succeeded", done: 7, failed: 3, unconfirmed: 1 }]);
  mount(<CardJobList listPath={path} />);
  expect(await screen.findByText(/7 of 10 invitations sent · 2 invitations not sent · 1 invitation not confirmed: it may have arrived/)).toBeVisible();
  expect(screen.queryByText(/could not be made/)).not.toBeInTheDocument();
});
