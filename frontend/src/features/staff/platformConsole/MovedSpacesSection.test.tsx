import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { MovedSpacesSection } from "./MovedSpacesSection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest }));

const digest = "a".repeat(64);
const receipt = { payload: { operation: "source_cutover" }, signer_fingerprint: "s", signature: "sig" };
const move = (id: number, name: string, over: object = {}) => ({ id, makerspace: { id: id + 100, name, slug: name.toLowerCase(), archived_at: "2026-12-01T00:00:00Z" },
  pairing_id: `p${id}`, migration_id: `m${id}`, archive_digest: digest, target_deployment_id: "t", target_fingerprint: "f", state: "migrated_out",
  migrated_out_at: "2026-12-01T00:00:00Z", reopened_at: null, receipt_id: `r${id}`, can_recover: true, ...over });
const reopened = move(8, "Old move", { state: "reopened", reopened_at: "2026-12-05T00:00:00Z", can_recover: false, reopened_without_receipt: true });
const posts: Array<[string, unknown]> = [];

beforeEach(() => {
  posts.length = 0;
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
    if (options?.method === "POST") { posts.push([path, options.body && JSON.parse(String(options.body))]); return { message: "ok", receipt }; }
    if (path.endsWith("/moves/7/receipt")) return { receipt };
    if (path.includes("/tenant-migrations/moves?")) return path.includes("page=2&")
      ? { count: 26, next: null, previous: "x", results: [move(3, "Oldest")] } : { count: 26, next: "x", previous: null, results: [move(7, "Forge"), reopened] };
    throw new StructuredApiError(404, { detail: "Not found." });
  });
});

function mount(hideEmpty = false) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MovedSpacesSection hideEmpty={hideEmpty} /></QueryClientProvider>);
}

it("reads the stored receipt again after a reload and writes nothing (screens-01b-r2 F3)", async () => {
  mount();
  const forge = within((await screen.findByRole("heading", { name: "Forge" })).closest("article")!);
  fireEvent.click(forge.getByRole("button", { name: "Get the switch-over receipt" }));
  expect(await screen.findByLabelText(/Source switch-over receipt/)).toHaveValue(JSON.stringify(receipt, null, 2));
  expect(screen.getByRole("button", { name: "Download receipt" })).toBeVisible();
  expect(posts).toEqual([]);
});

it("keeps a reopened move as history, without a way to recover it", async () => {
  mount();
  const old = within((await screen.findByRole("heading", { name: "Old move" })).closest("article")!);
  expect(old.getByText(/Opened again here/)).toBeVisible();
  expect(old.queryByLabelText(/You get it there with Stop the import for good/)).toBeNull();
  expect(old.queryByRole("button", { name: /Recover source/ })).toBeNull();
  expect(old.queryByRole("button", { name: "Get the switch-over receipt" })).toBeNull();
  expect(old.getByText(/If the lost server comes back, keep it closed to everyone but you/)).toBeVisible();
});

it("reaches a move that is older than the first page", async () => {
  mount();
  await screen.findByRole("heading", { name: "Forge" });
  fireEvent.click(screen.getByRole("button", { name: /Next/ }));
  expect(await screen.findByRole("heading", { name: "Oldest" })).toBeVisible();
});

it("recovers an archived source with the target's abort receipt", async () => {
  mount(true);
  fireEvent.change(await screen.findByLabelText(/You get it there with Stop the import for good/), { target: { value: JSON.stringify(receipt) } });
  fireEvent.click(screen.getByRole("button", { name: "Recover source Forge…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("Type Forge to confirm"), { target: { value: "Forge" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Recover source Forge" }));
  await waitFor(() => expect(posts).toEqual([["/admin/makerspace/107/tenant-migration/pairings/p7/recover", { receipt }]]));
  expect(await screen.findByText("Forge is open again on this server.")).toBeVisible();
});

it("a failed load offers Retry instead of claiming nothing moved", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Down" }));
  mount(true);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
  expect(screen.queryByText("No space has moved to another server.")).toBeNull();
});
