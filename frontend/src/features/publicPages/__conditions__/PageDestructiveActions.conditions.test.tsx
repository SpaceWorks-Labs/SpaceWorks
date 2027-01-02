import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { PublicPageBuilder } from "../PublicPageBuilder";
import { editorKey } from "../pageApi";
import { editorFixture } from "../pageFixtures";
import type { EditorState, PageOwner } from "../pageTypes";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest,
}));
vi.mock("../PageImage", () => ({
  PageImage: ({ alt }: { alt: string }) => <img alt={alt} />,
}));

const owner: PageOwner = { kind: "makerspace", id: 7 };
const path = "/admin/makerspaces/7/public-page/";
const initial = editorFixture({ assets: [
  { id: 8, alt_text: "Front door", pinned: false, preview_url: "/p/8", size_bytes: 10 },
  { id: 9, alt_text: "Old logo", pinned: true, preview_url: "/p/9", size_bytes: 10 },
] });

beforeEach(() => { staffRequest.mockReset(); });

function mount(write: (url: string, init: RequestInit) => Promise<EditorState>) {
  staffRequest.mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === path && !init?.method) return initial;
    if (init?.method === "POST" || init?.method === "DELETE") return write(url, init);
    throw new Error(`Unexpected page request: ${url}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><PublicPageBuilder owner={owner} /></QueryClientProvider>);
  return { client, invalidate };
}

it("confirms unpublication, cancels without a write and keeps the draft after publishing is removed", async () => {
  const saved = { ...initial, version: 3, published_revision_id: null };
  const write = vi.fn<(url: string, init: RequestInit) => Promise<EditorState>>().mockResolvedValue(saved);
  const { client, invalidate } = mount(write);
  const launcher = await screen.findByRole("button", { name: "Unpublish page" });
  const title = "Unpublish this page?";
  fireEvent.click(launcher);
  const dialog = within(screen.getByRole("dialog", { name: title }));
  expect(dialog.getByText("The public page will be hidden. Your draft and history are kept, and you can publish the page again.")).toBeVisible();
  expect(write).not.toHaveBeenCalled();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: title })).not.toBeInTheDocument());
  expect(write).not.toHaveBeenCalled();
  expect(client.getQueryData(editorKey(owner))).toEqual(initial);

  fireEvent.click(launcher);
  fireEvent.click(within(screen.getByRole("dialog", { name: title })).getByRole("button", { name: "Unpublish page" }));
  expect(await screen.findByText("Page unpublished. Your draft and history are retained.")).toBeVisible();
  expect(write).toHaveBeenCalledExactlyOnceWith(path + "unpublish/", { method: "POST", body: '{"version":2}' });
  expect(client.getQueryData(editorKey(owner))).toEqual(saved);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-page"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["page-revisions"] });
});

it("confirms permanent image deletion, cancels without a write and deletes only the selected unpinned image", async () => {
  const saved = { ...initial, version: 3, assets: initial.assets.filter(asset => asset.id !== 8) };
  let finish: (value: EditorState) => void = () => undefined;
  const write = vi.fn<(url: string, init: RequestInit) => Promise<EditorState>>()
    .mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { client, invalidate } = mount(write);
  const launcher = await screen.findByRole("button", { name: "Delete Front door" });
  expect(screen.getByRole("button", { name: "Delete Old logo" })).toBeDisabled();
  const title = "Delete this image?";
  fireEvent.click(launcher);
  const dialog = within(screen.getByRole("dialog", { name: title }));
  expect(dialog.getByText("This image will be removed from the page's image library. This cannot be undone.")).toBeVisible();
  expect(write).not.toHaveBeenCalled();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: title })).not.toBeInTheDocument());
  expect(write).not.toHaveBeenCalled();
  expect(client.getQueryData(editorKey(owner))).toEqual(initial);

  fireEvent.click(launcher);
  fireEvent.click(within(screen.getByRole("dialog", { name: title })).getByRole("button", { name: "Delete image" }));
  await waitFor(() => expect(launcher).toBeDisabled());
  fireEvent.click(launcher);
  expect(write).toHaveBeenCalledExactlyOnceWith(path + "assets/8/", { method: "DELETE", body: '{"version":2}' });
  finish(saved);
  await waitFor(() => expect(launcher).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "Delete Old logo" })).toBeDisabled();
  expect(client.getQueryData(editorKey(owner))).toEqual(saved);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-page"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["page-revisions"] });
});

it("keeps an image when the server refuses deletion with 409 asset_referenced", async () => {
  const detail = "A space notice shows this image.";
  const write = vi.fn<(url: string, init: RequestInit) => Promise<EditorState>>()
    .mockRejectedValue(apiError(409, { code: "asset_referenced", detail }));
  const { client, invalidate } = mount(write);
  const launcher = await screen.findByRole("button", { name: "Delete Front door" });
  fireEvent.click(launcher);
  const dialog = within(screen.getByRole("dialog", { name: "Delete this image?" }));
  fireEvent.click(dialog.getByRole("button", { name: "Delete image" }));
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText(detail)).toBeVisible();
  expect(alert.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 409, code: "asset_referenced" });
  expect(write).toHaveBeenCalledExactlyOnceWith(path + "assets/8/", { method: "DELETE", body: '{"version":2}' });
  expect(client.getQueryData(editorKey(owner))).toEqual(initial);
  expect(invalidate).not.toHaveBeenCalled();
  expect(launcher).toBeEnabled();
});
