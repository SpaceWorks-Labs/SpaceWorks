import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { publicV1Request, tenantPublicRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { PublicPrintRequestPage } from "../PublicPrintRequestPage";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://signed.test"); });

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), tenantPublicRequest: vi.fn(), publicV1Request: vi.fn() }));
vi.mock("../../../lib/tenant", () => ({ useTenant: () => ({
  mode: "single", slug: "lab", modules: new Set(["machine_service", "membership", "presence"]),
  bootstrap: { makerspace: { slug: "lab", name: "Lab" }, modules: ["machine_service", "membership", "presence"],
    features: ["machines.job_requests"], branding: {} },
}), useTenantPath: () => (path = "") => `/m/lab/${path}` }));
vi.mock("../../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));
vi.mock("../../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({}) }));
vi.mock("../../../lib/publicHome", () => ({ publicFamilies: () => [] }));
vi.mock("../../../components/layouts", () => ({
  PublicLayout: ({ children }: { children: ReactNode }) => <>{children}</>,
  PublicDetailLayout: ({ sections, actionCard }: { sections: { id: string; content: ReactNode }[]; actionCard: { form: ReactNode } }) =>
    <>{sections.map(section => <div key={section.id}>{section.content}</div>)}{actionCard.form}</>,
}));
vi.mock("../PublicPrintRequestPanels", () => ({ PrintStatusPanel: ({ publicToken, onStop, shared }: { publicToken?: string; onStop?: () => void; shared?: boolean }) =>
  <><p>Tracking {publicToken}{shared ? " on a shared screen" : ""}</p>{onStop ? <button type="button" onClick={onStop}>Stop tracking</button> : null}</> }));
vi.mock("../../payments/PricePreview", () => ({ PricePreview: () => null }));

const request = vi.mocked(tenantPublicRequest);
const base = "/public/lab/machine-service/3d-printer";
const payload = { website: "", queue_id: 7, title: "Bracket", consumable_pool_id: null, estimated_filament_grams: null, quantity: 1, file_ids: [] };
const submissions = () => request.mock.calls.filter(([, path]) => path === `${base}/requests`);
beforeEach(() => {
  window.history.replaceState({}, "", "/m/lab/print");
  localStorage.removeItem("tinkerspace.printStatus.lab");
  request.mockReset().mockImplementation(async (_slug, path) => path.endsWith("/queues") ? [{ id: 7 }] : []);
});
afterEach(() => { vi.unstubAllGlobals(); window.history.replaceState({}, "", "/"); });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<MemoryRouter><QueryClientProvider client={client}><PublicPrintRequestPage /></QueryClientProvider></MemoryRouter>);
  return { client, invalidate };
}

it("submits one job for two form events, refreshes pools and tracks the new token", async () => {
  let finish!: (result: unknown) => void;
  request.mockImplementation(async (_slug, path) => {
    if (path.endsWith("/queues")) return [{ id: 7 }];
    if (path.endsWith("/consumable-pools")) return [];
    if (path === `${base}/requests`) return new Promise(resolve => { finish = resolve; });
    throw new Error(`Unexpected path: ${path}`);
  });
  const { invalidate } = show();
  const title = await screen.findByRole("textbox", { name: "Title" });
  fireEvent.change(title, { target: { value: "  Bracket  " } });
  act(() => { fireEvent.submit(title.closest("form")!); fireEvent.submit(title.closest("form")!); });
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  expect(submissions()).toEqual([["lab", `${base}/requests`, { method: "POST", headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i) }, body: JSON.stringify(payload) }]]);
  finish({ public_token: "new-token", status: "submitted" });
  expect(await screen.findByText("Request sent.")).toBeVisible();
  expect(screen.getByText("Tracking new-token")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-printer-consumable-pools", "lab"] });
  await waitFor(() => expect(localStorage.getItem("tinkerspace.printStatus.lab")).toBe("new-token"));
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "machine_service is turned off for this makerspace.", "machine_service is turned off for this makerspace."],
  [404, "feature_disabled", "Job requests are switched off here.", "Job requests are switched off here."],
  [404, "machine_intake_unavailable", "Public machine-job intake is unavailable. Please ask staff.", "Public machine-job intake is unavailable. Please ask staff."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [403, "membership_required", "An active membership is required.", "An active membership is required."],
  [403, "presence_required", "An active presence session is required.", "An active presence session is required."],
  [403, "waiver_acceptance_required", "Accept the current makerspace waiver first.", "Accept the current makerspace waiver first."],
] as const)("shows %s %s without losing print details or setting a tracking token", async (status, code, detail, message) => {
  request.mockImplementation(async (_slug, path) => {
    if (path === `${base}/requests`) throw new StructuredApiError(status, { code, detail });
    return path.endsWith("/queues") ? [{ id: 7 }] : [];
  });
  const { client, invalidate } = show();
  const title = await screen.findByRole("textbox", { name: "Title" });
  fireEvent.change(title, { target: { value: "Bracket" } });
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(title).toHaveValue("Bracket");
  expect(screen.queryByText("Request sent.")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(submissions()).toHaveLength(1);
});

it("reuses the Idempotency-Key when a public print submission loses its response", async () => {
  let calls = 0;
  request.mockImplementation(async (_slug, path) => {
    if (path.endsWith("/queues")) return [{ id: 7 }];
    if (path === `${base}/requests`) {
      if (++calls === 1) throw new Error("Connection lost");
      return { public_token: "new-token", status: "pending" };
    }
    return [];
  });
  show();
  fireEvent.change(await screen.findByRole("textbox", { name: "Title" }), { target: { value: "Bracket" } });
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText("Connection lost")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText("Request sent.")).toBeVisible();
  expect(submissions()).toHaveLength(2);
  expect(submissions()[0][2]?.headers).toEqual({ "Idempotency-Key": expect.stringMatching(/^[\da-f-]{36}$/i) });
  expect(submissions()[1]).toEqual(submissions()[0]);
});

it("keeps HEIC screenshots out of the public print upload queue", async () => {
  show();
  const input = await screen.findByLabelText("Estimated print-time screenshots (Bambu Lab)");
  expect(input).toHaveAttribute("accept", ".png,.jpg,.jpeg,.webp,.pdf");
  fireEvent.change(input, { target: { files: [new File(["heic"], "photo.heic", { type: "image/heic" })] } });
  expect(screen.getByRole("alert")).toHaveTextContent("Choose a PNG, JPEG, WebP or PDF screenshot.");
  expect(request.mock.calls.some(([, path]) => path.endsWith("/uploads"))).toBe(false);
});

it("resends the staged upload after a 503 and attaches only the successful file", async () => {
  const file = new File(["model"], "bracket.stl", { type: "model/stl" });
  const uploadUrl = "https://signed.test/staging/bracket";
  const uploadHeaders = { "Content-Type": "model/stl" };
  const fetchUpload = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetchUpload);
  let presigns = 0;
  request.mockImplementation(async (_slug, path) => {
    if (path.endsWith("/queues")) return [{ id: 7 }];
    if (path.endsWith("/uploads")) {
      if (++presigns === 1) throw new StructuredApiError(503, { code: "storage_unavailable", detail: "Storage is unavailable." });
      return { file_id: 13, upload: { method: "PUT", url: uploadUrl, headers: uploadHeaders } };
    }
    if (path.endsWith("/requests")) return { public_token: "new-token", status: "pending" };
    return [];
  });
  const { client } = show();
  fireEvent.change(await screen.findByRole("textbox", { name: "Title" }), { target: { value: "Bracket" } });
  fireEvent.change(screen.getByLabelText("Model, CAD, or toolpath files"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText("Storage is unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(fetchUpload).not.toHaveBeenCalled();
  expect(submissions()).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText("Request sent.")).toBeVisible();
  const presignRequest = ["lab", `${base}/uploads`, { method: "POST",
    body: JSON.stringify({ kind: "stl", filename: "bracket.stl", size: file.size, content_type: "model/stl" }) }];
  expect(request.mock.calls.filter(([, path]) => path.endsWith("/uploads"))).toEqual([presignRequest, presignRequest]);
  expect(fetchUpload).toHaveBeenCalledExactlyOnceWith(uploadUrl, { method: "PUT", body: file, headers: uploadHeaders, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
  expect(submissions()).toEqual([["lab", `${base}/requests`, { method: "POST", headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i) }, body: JSON.stringify({ ...payload, file_ids: [13] }) }]]);
});

it("shows the closed intake state when there is no printer queue", async () => {
  request.mockResolvedValue([]);
  show();
  expect(await screen.findByText("3D printing isn't open for requests right now.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Send print request" })).not.toBeInTheDocument();
  expect(submissions()).toEqual([]);
});

const KEY = "tinkerspace.printStatus.lab";
it("stops tracking for good: the saved token and the link both go (screens-09 F10)", async () => {
  localStorage.setItem(KEY, "old-token");
  window.history.replaceState({}, "", "/m/lab/print?token=old-token");
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Stop tracking" }));
  expect(screen.queryByText("Tracking old-token")).toBeNull();
  expect(localStorage.getItem(KEY)).toBeNull();
  expect(window.location.search).toBe("");
});

it("forgets a job the server no longer knows (screens-09 F10)", async () => {
  localStorage.setItem(KEY, "gone-token");
  request.mockImplementation(async (_slug, path) => {
    if (path.endsWith("/queues")) return [{ id: 7 }];
    if (path.includes("gone-token")) throw new StructuredApiError(404, { detail: "Not found.", code: "not_found" });
    return [];
  });
  vi.mocked(publicV1Request).mockRejectedValue(new StructuredApiError(404, { detail: "Not found.", code: "not_found" }));
  show();
  expect(await screen.findByText("Tracking gone-token")).toBeVisible();
  await waitFor(() => expect(localStorage.getItem(KEY)).toBeNull());
});

it("neither shows nor keeps a tracked job on the shared desk (screens-09 F10)", async () => {
  sessionStorage.setItem("spaceworks.public-desk", "/m/lab/public-desk");
  localStorage.setItem(KEY, "somebody-else");
  request.mockImplementation(async (_slug, path) => path.endsWith("/queues") ? [{ id: 7 }]
    : path === `${base}/requests` ? { public_token: "mine", status: "submitted" } : []);
  show();
  fireEvent.change(await screen.findByRole("textbox", { name: "Title" }), { target: { value: "Bracket" } });
  expect(screen.queryByText(/somebody-else/)).toBeNull();
  localStorage.removeItem(KEY);
  fireEvent.click(screen.getByRole("button", { name: "Send print request" }));
  expect(await screen.findByText("Tracking mine on a shared screen")).toBeVisible();
  expect(localStorage.getItem(KEY)).toBeNull();
  sessionStorage.clear();
});
