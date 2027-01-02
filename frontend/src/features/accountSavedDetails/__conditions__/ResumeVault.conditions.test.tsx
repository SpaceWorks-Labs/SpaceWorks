import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { ResumeVault } from "../ResumeVault";
import { savedDetailsKey, type SavedField } from "../types";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: request,
}));
const asset_id = 41;
const sha256 = "a".repeat(64);
const actorId = 17;
const saved: SavedField = { field_key: "resume", value: { asset_id, sha256 }, version: 2, sensitive: true, default_save: false };
const asset = { asset_id, state: "ready", sha256, bytes: 20, version: 3, generation: 1 };
const root = "/member/saved-details/";
const assetPath = `${root}resume-assets/${asset_id}/`;
function mount(value?: SavedField) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><ResumeVault actorId={actorId} saved={value} /></QueryClientProvider>);
  return { client, invalidate };
}
/** The status line is a bold heading plus the state; match the whole announced line. */
const vaultStatus = (text: string) => (_: string, node: Element | null) => node?.getAttribute("role") === "status" && node.textContent === text;
function select(file: File) {
  fireEvent.change(screen.getByLabelText("Private résumé"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("button", { name: "Upload PDF" }));
}
beforeEach(() => { request.mockReset(); });
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it("presigns a PDF, uploads only to staging and completes the exact generation once", async () => {
  const staging = { url: "https://storage.example.invalid/resume", fields: { key: "staging/account/fake-key" },
    method: "POST", expires_at: "2099-01-01T00:00:00Z" };
  const uploading = { ...asset, state: "uploading", sha256: "", version: 1, bytes: 3 };
  let completed = false;
  request.mockImplementation(async (path: string, options?: RequestInit) => {
    if (path === `${root}resume-assets/` && options?.method === "POST") return { ...uploading, upload: staging };
    if (path === `${assetPath}complete/` && options?.method === "POST") {
      completed = true;
      return { asset_id, state: "validating", status_url: `/api/v1${assetPath}` };
    }
    if (path === assetPath && !options) return completed ? { ...asset, bytes: 3 } : uploading;
    throw new Error(`Unexpected résumé request: ${options?.method ?? "GET"} ${path}`);
  });
  const transport = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", transport);
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example.invalid");
  const { client, invalidate } = mount();
  const file = new File(["pdf"], "example.pdf", { type: "application/pdf" });
  select(file);
  expect(await screen.findByText(vaultStatus("Résumé Ready to download"))).toBeVisible();
  const writes = request.mock.calls.filter(([, options]) => options?.method === "POST");
  expect(writes).toHaveLength(2);
  const [start, complete] = writes;
  expect(start).toEqual([`${root}resume-assets/`, {
    method: "POST", body: JSON.stringify({ filename: "example.pdf", mime: "application/pdf", bytes: 3 }),
    headers: { "Idempotency-Key": expect.stringMatching(/^[a-f0-9-]{36}$/i) },
  }]);
  const id = complete[1].headers["Idempotency-Key"];
  expect(complete).toEqual([`${assetPath}complete/`, {
    method: "POST", body: JSON.stringify({ operation_id: id, expected_version: 1, generation: 1 }),
    headers: { "Idempotency-Key": id },
  }]);
  const [[url, options]] = transport.mock.calls;
  expect(String(url)).toBe(staging.url);
  expect(options).toEqual({ method: "POST", body: expect.any(FormData), credentials: "omit", cache: "no-store", redirect: "error",
    referrerPolicy: "no-referrer", signal: expect.any(AbortSignal) });
  expect(options.body.get("key")).toBe(staging.fields.key);
  expect(options.body.get("file")).toMatchObject({ name: file.name, type: file.type, size: file.size });
  expect(transport).toHaveBeenCalledOnce();
  expect(client.getQueryData([...savedDetailsKey(actorId), "resume", asset_id])).toMatchObject({ state: "ready" });
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: savedDetailsKey(actorId) }));
});

it("requires separate save consent and reloads without losing the PDF on a stale version", async () => {
  request.mockImplementation((_: string, options?: RequestInit) => options
    ? Promise.reject(apiError(409, { code: "stale_version", current_version: 3 }))
    : Promise.resolve(asset));
  const { invalidate } = mount(saved);
  const consent = await screen.findByRole("checkbox", { name: "Save this résumé to my private details" });
  const save = screen.getByRole("button", { name: "Save résumé" });
  expect(consent).not.toBeChecked();
  expect(save).toBeDisabled();
  fireEvent.click(consent);
  fireEvent.click(save);
  expect((await screen.findByRole("alert")).textContent).toBe("Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again.");
  const write = request.mock.calls.find(([, options]) => options?.method === "PUT")!;
  const id = write[1].headers["Idempotency-Key"];
  expect(write).toEqual([`${root}resume/`, {
    method: "PUT", body: JSON.stringify({ operation_id: id, expected_version: 2, value: { asset_id, sha256 }, save_consent: true }),
    headers: { "Idempotency-Key": id },
  }]);
  expect(consent).not.toBeChecked();
  expect(save).toBeDisabled();
  expect(screen.getByText(vaultStatus("Résumé Ready to download"))).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: savedDetailsKey(actorId) });
});

it("cancels résumé removal without deleting anything", async () => {
  request.mockResolvedValue(asset);
  mount(saved);
  fireEvent.click(await screen.findByRole("button", { name: "Delete uploaded résumé…" }));
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription("The private copy is deleted. Copies already submitted to an event stay with that event.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[assetPath]]);
});

it("retries a storage status outage and conceals a missing résumé", async () => {
  request.mockRejectedValueOnce(apiError(503, { code: "storage_unavailable", detail: "Saved details are temporarily unavailable. Try again." }))
    .mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Résumé not found." }));
  mount(saved);
  expect((await screen.findByRole("alert")).textContent).toBe("Saved details are temporarily unavailable. Try again.");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("This item doesn't exist or you can't access it."));
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[assetPath], [assetPath]]);
});

it("rejects an invalid PDF selection before making any request", async () => {
  mount();
  select(new File(["text"], "example.txt", { type: "text/plain" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Choose a PDF of at most 10 MiB.");
  expect(request).not.toHaveBeenCalled();
});

it("explains the account PDF budget without attempting storage or completion", async () => {
  const detail = "Delete an old résumé before uploading another.";
  request.mockRejectedValueOnce(apiError(413, { code: "account_asset_budget_exceeded", detail }));
  const transport = vi.fn();
  vi.stubGlobal("fetch", transport);
  mount();
  select(new File(["pdf"], "example.pdf", { type: "application/pdf" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenCalledOnce();
  expect(transport).not.toHaveBeenCalled();
});

it.each([
  ["uploading", "Upload in progress"], ["validating", "Checking file safety"], ["failed", "Upload failed"],
  ["deleting", "Deleting"], ["deleted", "Deleted"],
] as const)(
  "withholds the ready-only actions while a résumé is %s", async (state, display) => {
    request.mockResolvedValueOnce({ ...asset, state });
    mount(saved);
    expect(await screen.findByText(vaultStatus("Résumé " + display))).toBeVisible();
    expect(screen.queryByRole("button", { name: "Download PDF" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save résumé" })).toBeNull();
    const remove = screen.queryByRole("button", { name: "Delete uploaded résumé…" });
    expect(Boolean(remove)).toBe(state !== "deleting" && state !== "deleted");
    expect(request.mock.calls).toEqual([[assetPath]]);
  },
);

it("deletes only the confirmed PDF using the latest version and refreshes the private vault", async () => {
  const latest = { ...asset, version: 4 };
  const deleting = { ...latest, state: "deleting" };
  request.mockResolvedValueOnce(asset).mockResolvedValueOnce(latest).mockResolvedValueOnce(deleting).mockResolvedValueOnce(deleting);
  const { invalidate } = mount(saved);
  fireEvent.click(await screen.findByRole("button", { name: "Delete uploaded résumé…" }));
  expect(request.mock.calls).toEqual([[assetPath]]);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText(vaultStatus("Résumé Deleting"))).toBeVisible();
  const write = request.mock.calls.find(([, options]) => options?.method === "DELETE")!;
  const id = write[1].headers["Idempotency-Key"];
  expect(write).toEqual([assetPath, {
    method: "DELETE", headers: { "Idempotency-Key": id },
    body: JSON.stringify({ operation_id: id, expected_version: 4 }),
  }]);
  expect(request.mock.calls.slice(0, 2)).toEqual([[assetPath], [assetPath]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: savedDetailsKey(actorId) });
  expect(screen.queryByRole("button", { name: "Download PDF" })).toBeNull();
});
