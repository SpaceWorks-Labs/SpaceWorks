// screens-06 F1, F11, F12, F15, F20-F22: the whole designer, with real pointer and typing order.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AssetLibrary } from "./AssetLibrary";
import type { CardDesign, CardDocument, Layer } from "./cardTypes";
import { CardDesigner } from "./CardDesigner";
import { doc, layer } from "./designerFixtures.test";
import { StudioAssetsProvider } from "./studioAssets";
import { useCardDesign } from "./useCardDesign";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));

const MODE = "spaceworks.card-studio-mode";
const designWith = (document: CardDocument) => ({ id: 7, domain: "member_cards", name: "Default", target_label: "Space default", status: "published",
  document, revision: 4, published_revision: 4, published_at: "2026-11-01T10:00:00Z", has_unpublished_changes: false,
  pending_approval: null, last_review: null, needs_approval: false, can_approve: false, can_edit: true,
  updated_at: "2026-11-01T10:00:00Z" }) as unknown as CardDesign;
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

function open(layers: Layer[]) {
  const design = designWith(doc(layers));
  api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/admin/card-designs/7") return init?.method === "PUT" ? { ...design, revision: 5 } : design;
    return [];
  });
  return render(<QueryClientProvider client={client()}><CardDesigner designId={7} canEdit title="Test design" /></QueryClientProvider>);
}
const card = () => screen.findByRole("group", { name: /front of the card/i });
const onCard = async (name: RegExp) => within(await card()).getByRole("button", { name });
const choose = async (name: RegExp) => { const node = await onCard(name); fireEvent.pointerDown(node); fireEvent.pointerUp(node); };
const rotation = () => screen.getByRole("spinbutton", { name: /Rotation/ });
const saved = async () => {
  const body = await waitFor(() => {
    const call = api.staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT").at(-1);
    expect(call).toBeDefined();
    return JSON.parse(call![1].body);
  }, { timeout: 3000 });
  return Object.fromEntries((body.document.front.layers as Layer[]).map((item) => [item.id, item]));
};
const band = (id: string, more: Partial<Layer> = {}) => layer({ id, kind: "band", name: id, x_mm: 5, y_mm: 5, w_mm: 20, h_mm: 10, fill: "#006E63", ...more });

beforeEach(() => { api.staffRequest.mockReset(); api.staffRequestBlob.mockReset(); window.localStorage.setItem(MODE, "advanced"); });
afterEach(() => vi.unstubAllGlobals());

describe("a typed value belongs to the layer it was typed for (F1)", () => {
  it.each([["the same value", 0], ["another value", 90]])("when the next layer has %s", async (_name, other) => {
    open([band("Alpha"), band("Beta", { y_mm: 30, rotation: other })]);
    await choose(/Alpha layer/);
    fireEvent.change(rotation(), { target: { value: "45" } });
    await choose(/Beta layer/);
    expect(rotation()).toHaveValue(other);
    fireEvent.blur(rotation());
    const layers = await saved();
    expect([layers.Alpha.rotation, layers.Beta.rotation]).toEqual([45, other]);
  });

  it("when the person clicks the blank card, and one undo takes it back", async () => {
    open([band("Alpha")]);
    await choose(/Alpha layer/);
    fireEvent.change(rotation(), { target: { value: "45" } });
    fireEvent.pointerDown(await card());
    fireEvent.pointerUp(await card());
    await choose(/Alpha layer/);
    expect(rotation()).toHaveValue(45);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(rotation()).toHaveValue(0);
    fireEvent.click(screen.getByRole("button", { name: "Redo" }));
    expect(rotation()).toHaveValue(45);
  });

  it("when the designer closes", async () => {
    const view = open([band("Alpha")]);
    await choose(/Alpha layer/);
    fireEvent.change(rotation(), { target: { value: "45" } });
    view.unmount();
    expect((await saved()).Alpha.rotation).toBe(45);
  });

  it("a letter selection in one text never styles the next one", async () => {
    const words = (id: string, y_mm: number) => layer({ id, kind: "text", name: id, text: "Workshop", x_mm: 5, y_mm, w_mm: 40, h_mm: 6, colour: "#142C2A" });
    open([words("One", 5), words("Two", 30)]);
    await choose(/One layer/);
    const area = () => document.querySelector<HTMLTextAreaElement>("textarea")!;
    area().setSelectionRange(0, 4);
    fireEvent.select(area());
    expect(screen.getByRole("group", { name: "Style the selected words" })).toBeInTheDocument();
    await choose(/Two layer/);
    expect(screen.getByRole("group", { name: "Style all the text" })).toBeInTheDocument();
  });
});

describe("undo steps (F15)", () => {
  const hook = () => renderHook(() => useCardDesign(designWith(doc([band("Alpha")])), true),
    { wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={shared}>{children}</QueryClientProvider> });
  const shared = client();
  const set = (patch: Partial<Layer>) => (current: CardDocument) =>
    ({ ...current, front: { ...current.front, layers: current.front.layers.map((item) => ({ ...item, ...patch })) } });

  it("typing a line is one step, so the move before it can still be undone", () => {
    const { result } = hook();
    const first = () => result.current.document.front.layers[0];
    act(() => result.current.update(set({ x_mm: 30 })));
    for (let count = 1; count <= 60; count++) act(() => result.current.update(set({ text: "x".repeat(count) }), "join"));
    act(() => result.current.undo());
    expect(first().text ?? "").toBe("");
    expect(first().x_mm).toBe(30);
    act(() => result.current.undo());
    expect(first().x_mm).toBe(5);
    act(() => result.current.redo());
    act(() => result.current.redo());
    expect(first().text).toHaveLength(60);
  });

  it("another setting, a pause or an undo starts a new step", () => {
    vi.useFakeTimers();
    try {
      const { result } = hook();
      const first = () => result.current.document.front.layers[0];
      act(() => result.current.update(set({ text: "a" }), "join"));
      act(() => result.current.update(set({ opacity: 50 }), "join"));
      act(() => result.current.undo());
      expect([first().text, first().opacity]).toEqual(["a", band("Alpha").opacity]);
      act(() => result.current.update(set({ text: "ab" }), "join"));
      act(() => { vi.advanceTimersByTime(1500); });
      act(() => result.current.update(set({ text: "abc" }), "join"));
      act(() => result.current.undo());
      expect(first().text).toBe("ab");
      act(() => result.current.undo());
      expect(first().text).toBe("a");
    } finally { vi.useRealTimers(); }
  });
});

describe("checks (F11, F12)", () => {
  const logo = layer({ id: "Mark", kind: "logo", name: "Mark", source: "space", x_mm: 5, y_mm: 5, w_mm: 10, h_mm: 10 });
  const menuCount = () => {
    fireEvent.click(screen.getByRole("button", { name: "File" }));
    const item = screen.getByRole("menuitem", { name: /^Checks/ });
    return { item, count: Number(/\((\d+)/.exec(item.textContent ?? "")?.[1] ?? 0) };
  };

  it("the menu counts every problem the panel lists, the missing alt text too", async () => {
    open([logo]);
    await card();
    const { item, count } = menuCount();
    fireEvent.click(item);
    const rows = within(screen.getByRole("list", { name: "Issues" })).getAllByRole("listitem");
    expect(rows.some((row) => /no alt text/.test(row.textContent ?? ""))).toBe(true);
    expect(count).toBe(rows.length);
  });

  it("on a phone the list opens in a dialog and the saved mode stays", async () => {
    window.localStorage.setItem(MODE, "quick");
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width: 639px"), media: query,
      addEventListener: () => undefined, removeEventListener: () => undefined }));
    open([logo]);
    await card();
    fireEvent.click(menuCount().item);
    const dialog = await screen.findByRole("dialog", { name: "Checks" });
    expect(within(dialog).getAllByRole("listitem").length).toBeGreaterThan(0);
    expect(window.localStorage.getItem(MODE)).toBe("quick");
    // F20: a read-only layer leaves touch scrolling to the page.
    expect(await onCard(/Mark layer/)).not.toHaveClass("touch-none");
  });
});

it("a picture that cannot load says so instead of spinning (F21)", async () => {
  const picture = { asset_id: "gone", kind: "image", width_px: 100, height_px: 60, size_bytes: 100, created_at: "2026-12-01T00:00:00Z", mean_colour: "#FFFFFF" };
  api.staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [picture] });
  render(<QueryClientProvider client={client()}><StudioAssetsProvider value={{ load: async () => { throw new Error("gone"); }, upload: vi.fn() }}>
    <AssetLibrary designId={7} side={doc([]).front} stock="cr80-landscape" readOnly onBackground={vi.fn()} onAdd={vi.fn()} onAssetColour={vi.fn()} />
  </StudioAssetsProvider></QueryClientProvider>);
  expect(await screen.findByText("This picture could not be loaded.")).toBeVisible();
});

it.each(["Enter", "Escape"])("returns focus to the layer after a rename ended with %s (F22)", async (key) => {
  open([band("Alpha")]);
  await card();
  fireEvent.click(screen.getByRole("button", { name: "Layers" }));
  fireEvent.click(screen.getByRole("button", { name: "Rename Alpha" }));
  fireEvent.keyDown(screen.getByRole("textbox", { name: "Layer name" }), { key });
  await waitFor(() => expect(within(screen.getByRole("list", { name: "Layers, top first" })).getByRole("button", { name: "Alpha" })).toHaveFocus());
});
