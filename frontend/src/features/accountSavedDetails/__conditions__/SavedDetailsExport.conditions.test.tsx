import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { SavedDetailsExport } from "../SavedDetailsExport";
import { savedDetailsKey } from "../types";

const { request, blob, saveBlob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn(), saveBlob: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: request, memberRequestBlob: blob,
}));

// The operator's contact below the archive is its own request (decision 2365): here it is loaded.
vi.mock("../../legal/legalApi", async original => ({ ...await original<typeof import("../../legal/legalApi")>(),
  useLegalPage: () => ({ data: { source: "platform", markdown: "# Imprint\n\nAsk the front office." }, error: null, refetch: vi.fn() }) }));
vi.mock("../api", async original => ({ ...await original<typeof import("../api")>(), saveBlob }));

const actorId = 42;
const job_id = "11111111-1111-4111-8111-111111111111";
const path = "/member/saved-details/export/";
const create = () => screen.getByRole("button", { name: "Create saved details archive" });
function mount() {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><SavedDetailsExport actorId={actorId} /></QueryClientProvider>);
  return client;
}
beforeEach(() => { request.mockReset(); blob.mockReset(); saveBlob.mockReset(); });

it("creates one private archive, caches its status and downloads only when ready", async () => {
  let finish!: (value: object) => void;
  request.mockResolvedValueOnce({ job_id, state: "queued" })
    .mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; }));
  blob.mockRejectedValueOnce(apiError(410, { code: "export_expired", detail: "Create a fresh export." }));
  const client = mount();
  fireEvent.click(create());
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(create()).toBeDisabled();
  fireEvent.click(create());
  expect(screen.queryByRole("button", { name: "Download archive" })).toBeNull();
  const op = request.mock.calls[0][1].headers["Idempotency-Key"];
  expect(op).toMatch(/^[a-f0-9-]{36}$/i);
  expect(request.mock.calls).toEqual([[path, { method: "POST", body: "{}", headers: { "Idempotency-Key": op } }], [`${path}${job_id}/`]]);
  finish({ job_id, state: "ready" });
  fireEvent.click(await screen.findByRole("button", { name: "Download archive" }));
  expect(client.getQueryData([...savedDetailsKey(actorId), "export", job_id])).toEqual({ job_id, state: "ready" });
  expect((await screen.findByRole("alert")).textContent).toBe("Create a fresh export.");
  expect(blob).toHaveBeenCalledExactlyOnceWith(`${path}${job_id}/download/`);
  expect(screen.queryByRole("button", { name: "Download archive" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry archive status" })).toBeNull();
});

it("uses canonical copy when an archive disappears and permits a fresh request", async () => {
  request.mockResolvedValueOnce({ job_id, state: "queued" })
    .mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Export not found." }));
  mount();
  fireEvent.click(create());
  expect((await screen.findByRole("alert")).textContent).toBe("This item doesn't exist or you can't access it.");
  expect(create()).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Retry archive status" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Download archive" })).toBeNull();
  expect(blob).not.toHaveBeenCalled();
});

it("explains an archive already in progress without an automatic retry", async () => {
  const detail = "An export is already being prepared.";
  request.mockRejectedValueOnce(apiError(409, { code: "export_pending", detail }));
  mount();
  fireEvent.click(create());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: /retry/i })).toBeNull();
  expect(request).toHaveBeenCalledOnce();
});

it.each([
  ["queued", "waiting to be prepared"], ["building", "being prepared"],
  ["failed", "preparation failed"], ["expired", "expired"],
] as const)("keeps a %s archive unavailable for download", async (state, label) => {
  request.mockResolvedValueOnce({ job_id, state: "queued" }).mockResolvedValueOnce({ job_id, state });
  mount();
  fireEvent.click(create());
  expect(await screen.findByText("Archive: " + label)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Download archive" })).toBeNull();
  expect(create()).toHaveProperty("disabled", state === "queued" || state === "building");
  expect(blob).not.toHaveBeenCalled();
});

it.each([
  [401, "not_authenticated", "Authentication credentials were not provided."],
  [403, "permission_denied", "Use an active member account."],
  [423, "pii_write_fenced", "Protected writes are temporarily paused."],
] as const)("keeps archive creation refused on %s %s", async (status, code, detail) => {
  request.mockRejectedValueOnce(apiError(status, { code, detail }));
  mount();
  fireEvent.click(create());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: /retry|download/i })).toBeNull();
  expect(request).toHaveBeenCalledOnce();
});

it("downloads the ready archive only once and passes the exact blob to the browser", async () => {
  let complete!: (value: Blob) => void;
  request.mockResolvedValueOnce({ job_id, state: "queued" }).mockResolvedValueOnce({ job_id, state: "ready" });
  blob.mockReturnValueOnce(new Promise<Blob>(resolve => { complete = resolve; }));
  mount();
  fireEvent.click(create());
  const download = await screen.findByRole("button", { name: "Download archive" });
  fireEvent.click(download);
  await waitFor(() => expect(download).toBeDisabled());
  fireEvent.click(download);
  expect(blob).toHaveBeenCalledExactlyOnceWith(`${path}${job_id}/download/`);
  const archive = new Blob(["fake archive"], { type: "application/zip" });
  complete(archive);
  await waitFor(() => expect(saveBlob).toHaveBeenCalledExactlyOnceWith(archive, "saved-details.zip"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Ask the front office.")).toBeInTheDocument();
});
