import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { MovedSpacesSection } from "./MovedSpacesSection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest }));

const digest = "a".repeat(64);
const receipt = { payload: { operation: "source_cutover" }, signer_fingerprint: "s", signature: "sig" };
const pairing = (over: object) => ({ id: "p7", migration_id: "m7", source_tenant_id: "7", archive_digest: digest, ...over });
const health: Record<string, object> = { "7": { id: 7, name: "Forge", archived_at: "2026-12-01T00:00:00Z" }, "8": { id: 8, name: "Live space", archived_at: null } };
const posts: Array<[string, unknown]> = [];

beforeEach(() => {
  posts.length = 0;
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
    if (options?.method === "POST") { posts.push([path, options.body && JSON.parse(String(options.body))]); return { message: "ok", receipt }; }
    // 8 is still open here, 9 is an id of the other server.
    if (path.endsWith("/pairings")) return [pairing({}), pairing({ id: "p8", source_tenant_id: "8" }), pairing({ id: "p9", source_tenant_id: "9" })];
    if (path.endsWith("/exports")) return [{ id: "e", archive_digest: digest, status: "available" }];
    const id = path.split("/").pop()!;
    if (health[id]) return health[id];
    throw new StructuredApiError(404, { detail: "Not found." });
  });
});

function mount(hideEmpty = false) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MovedSpacesSection hideEmpty={hideEmpty} /></QueryClientProvider>);
}

it("lists only archived spaces moved from this server and fetches the receipt again after a reload", async () => {
  mount();
  expect(await screen.findByRole("heading", { name: "Forge" })).toBeVisible();
  expect(screen.queryByText("Live space")).toBeNull();
  expect(posts).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Get the switch-over receipt" }));
  expect(await screen.findByLabelText(/Source switch-over receipt/)).toHaveValue(JSON.stringify(receipt, null, 2));
  expect(posts[0][0]).toBe("/admin/makerspace/7/tenant-migration/pairings/p7/archive-source");
  expect(screen.getByRole("button", { name: "Download receipt" })).toBeVisible();
});

it("recovers an archived source with the target's abort receipt", async () => {
  mount(true);
  fireEvent.change(await screen.findByLabelText(/Target ABORTED receipt/), { target: { value: JSON.stringify(receipt) } });
  fireEvent.click(screen.getByRole("button", { name: "Recover source Forge…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("Type Forge to confirm"), { target: { value: "Forge" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Recover source Forge" }));
  await waitFor(() => expect(posts).toEqual([["/admin/makerspace/7/tenant-migration/pairings/p7/recover", { receipt }]]));
  expect(await screen.findByText("Forge is open again on this server.")).toBeVisible();
});

it("a failed load offers Retry instead of claiming nothing moved", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Down" }));
  mount(true);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
  expect(screen.queryByText("No archived space has moved to another server.")).toBeNull();
});
