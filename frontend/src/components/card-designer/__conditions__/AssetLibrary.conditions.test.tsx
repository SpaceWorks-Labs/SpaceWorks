import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { AssetLibrary } from "../AssetLibrary";
import type { Side } from "../cardTypes";

vi.mock("../CardLayerView", () => ({ useAssetUrl: () => null, useAssetResult: () => ({ url: null, failed: false }) }));

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/card-designs/3/asset-library";
const asset = { asset_id: "f5c56c5e-46f7-4298-a00b-7dcc188e4a70", kind: "image", width_px: 100, height_px: 80,
  mean_colour: "#334455", size_bytes: 100, created_at: "2026-11-12T00:00:00Z" };
const assetPath = `${path}/${asset.asset_id}`;
// The library asks for the standard page (line-web-01-r2 F1).
const listPath = `${path}?page=1`;
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const key = ["card-design-asset-library", 3];
// Each picture action names its picture (position, size, added date), so a screen reader can tell rows apart.
const DELETE = /^Delete… Picture 1, 100 × 80 px, added /;
const show = (readOnly = false) => mount(<AssetLibrary designId={3} stock="cr80-landscape"
  side={{ layers: [] } as unknown as Side} readOnly={readOnly} onBackground={vi.fn()} onAdd={vi.fn()} onAssetColour={vi.fn()} />);

it("discloses the delete scope, cancels without a request, then deletes once and refreshes", async () => {
  request.mockResolvedValueOnce(page([asset])).mockResolvedValueOnce(undefined).mockResolvedValueOnce(page([]));
  const { invalidate } = show();
  const remove = await screen.findByRole("button", { name: DELETE });
  expect(remove).toHaveTextContent("Delete…");
  fireEvent.click(remove);
  expect(screen.getByText(/^Picture 1, 100 × 80 px, added .+ is removed from the space's library for every design\. A picture still in use cannot be deleted\.$/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(listPath);
  fireEvent.click(remove);
  fireEvent.click(screen.getByRole("button", { name: "Delete picture" }));
  expect(await screen.findByText("Picture deleted; its storage is free again.")).toBeVisible();
  expect(await screen.findByText("No pictures yet.")).toBeVisible();
  expect(request.mock.calls).toEqual([[listPath], [assetPath, { method: "DELETE" }], [listPath]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
});

it("hides upload, use and delete actions on a read-only design", async () => {
  request.mockResolvedValue(page([asset]));
  show(true);
  expect(await screen.findByText("100 × 80 px")).toBeVisible();
  expect(screen.queryByRole("button", { name: /delete|background|add to card|upload/i })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(listPath);
});

it.each([
  [400, "asset_in_use", "This picture is still used by a design, a saved version or a template. Remove it there first.", "This picture is still used by a design, a saved version or a template. Remove it there first."],
  [403, "permission_denied", "You cannot edit this card design.", "You cannot edit this card design."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("keeps the picture and explains a %s %s delete refusal", async (status, code, detail, message) => {
  request.mockResolvedValueOnce(page([asset])).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const { client, invalidate } = show();
  fireEvent.click(await screen.findByRole("button", { name: DELETE }));
  fireEvent.click(screen.getByRole("button", { name: "Delete picture" }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
  expect(screen.getByText("100 × 80 px")).toBeVisible();
  expect(invalidate).not.toHaveBeenCalled();
});

it("uses canonical copy on a concealed 404 library read", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const { client } = show();
  await waitFor(() => expect(client.getQueryState(key)?.error).toMatchObject({ status: 404, code: "not_found" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
});

it("offers Retry when a 503 blocks reading the library", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "The artwork library is unavailable." }))
    .mockResolvedValueOnce(page([]));
  const { client } = show();
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByText("No pictures yet.")).toBeVisible();
});
