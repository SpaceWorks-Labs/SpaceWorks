import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { expect, it, vi } from "vitest";

import type { CardLibraryAsset } from "../../generated/api";
import { AssetLibrary } from "./AssetLibrary";
import { CardCanvas } from "./CardCanvas";
import { CardSampler } from "./EyedropperButton";
import { CardDesigner } from "./CardDesigner";
import { layerContrast, unreadable } from "./contrast";
import { BackgroundPicker } from "./BackgroundPicker";
import { DesignActions } from "./DesignActions";
import { FieldsPanel } from "./FieldsPanel";
import { ImageCropDialog } from "./ImageCropDialog";
import { LayerList } from "./LayerList";
import { NumberInput } from "./inspectorFields";
import { PhotoLayerView } from "./layerViewsImage";
import { preflight } from "./preflight";
import { useCardDesign } from "./useCardDesign";
import { StudioAssetsProvider } from "./studioAssets";
import { designKey } from "./designerApi";
import { doc, layer } from "./designerFixtures.test";
import type { Background, CardDesign, Side } from "./cardTypes";
import type { PanelProps } from "./studioRegistry/types";

const request = vi.hoisted(() => vi.fn(async (..._args: unknown[]) => ({})));
vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
const queryClient = () => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
const provider = (client = queryClient()) => function Provider({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
};
const design = { id: 1, domain: "member_cards", name: "Test", revision: 5, status: "draft", document: doc([]) } as CardDesign;

it("uses the same contrast cases as the publishing service", () => {
  const cases = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/line_web_01_contrast.json"), "utf8")) as
    { label: string; side: Side; ratio: number | null; fails: boolean }[];
  for (const vector of cases) {
    const ratio = layerContrast(vector.side, 0);
    if (vector.ratio === null) expect(ratio, vector.label).toBeNull();
    else expect(ratio, vector.label).toBeCloseTo(vector.ratio, 5);
    expect(unreadable(vector.side), vector.label).toEqual(vector.fails ? vector.side.layers : []);
  }
});

it("starts from the cached document when the designer switches records", () => {
  const client = queryClient();
  client.setQueryData(designKey(1), { ...design, document: doc([layer({ kind: "text", text: "First document" })]) });
  client.setQueryData(designKey(2), { ...design, id: 2, document: doc([layer({ kind: "text", text: "Second document" })]) });
  const view = render(<CardDesigner designId={1} canEdit={false} />, { wrapper: provider(client) });
  expect(screen.getByText("First document")).toBeInTheDocument();
  view.rerender(<CardDesigner designId={2} canEdit={false} />);
  expect(screen.queryByText("First document")).toBeNull();
  expect(screen.getByText("Second document")).toBeInTheDocument();
});

it("keeps the published-version notice visible after a draft saves", () => {
  render(<DesignActions design={{ ...design, has_unpublished_changes: true, published_at: "2026-12-01" }}
    saveStatus="saved" saveError={null} canEdit flush={async () => true} onRetry={vi.fn()} onReload={vi.fn()} />, { wrapper: provider() });
  expect(screen.getByText("Cards keep the last published version until you publish.").className).not.toMatch(/hidden|min-\[/);
});

it("merges a delayed background upload with the latest fit", async () => {
  let resolveUpload!: (value: { asset_id: string; mean_colour: string }) => void;
  const upload = vi.fn(() => new Promise<{ asset_id: string; mean_colour: string }>(resolve => { resolveUpload = resolve; }));
  function Background() {
    const [background, setBackground] = useState<Background>({ kind: "image", asset_id: "old", fit: "cover", dim_pct: 0 });
    return <BackgroundPicker designId={1} background={background} onChange={setBackground} onAssetColour={vi.fn()} readOnly={false} />;
  }
  render(<StudioAssetsProvider value={{ upload, load: async () => "" }}><Background /></StudioAssetsProvider>);
  fireEvent.change(screen.getByLabelText("Replace the image"), { target: { files: [new File(["a"], "a.png")] } });
  fireEvent.change(screen.getByLabelText("Fit"), { target: { value: "contain" } });
  await act(async () => resolveUpload({ asset_id: "new", mean_colour: "#FFFFFF" }));
  expect(screen.getByLabelText("Fit")).toHaveValue("contain");
});

it("lists Seat among event fields", () => {
  const props = { design: { id: 1, domain: "event_ticket" }, document: doc([]), sideName: "front",
    selection: [], values: {}, readOnly: false, editing: {} as PanelProps["editing"], update: vi.fn(), onAssetColour: vi.fn() } satisfies PanelProps;
  render(<FieldsPanel {...props} />);
  expect(within(screen.getByRole("region", { name: "Event and ticket" })).getByRole("button", { name: /Seat/ })).toBeInTheDocument();
  expect(screen.queryByText("Programme answers")).toBeNull();
});

it("opens an existing frame with its saved crop", () => {
  const apply = vi.fn();
  const view = render(<ImageCropDialog source="/picture.png" mode="zoomFocal" shape="rect" aspect={1.2}
    initial={{ zoom: 2.4, focal_x_pct: 20, focal_y_pct: 70 }} onApply={apply} onCancel={vi.fn()} />);
  const image = view.baseElement.querySelector("img")!;
  Object.defineProperties(image, { naturalWidth: { value: 100 }, naturalHeight: { value: 100 } });
  fireEvent.load(image);
  expect(screen.getByRole("slider", { name: /Zoom/ })).toHaveValue("2.4");
  fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
  expect(apply).toHaveBeenCalledExactlyOnceWith({ zoom: 2.4, focal_x_pct: 20, focal_y_pct: 70 });
});

it("refreshes an uncontrolled group name after undo", () => {
  const renderGroup = (name: string) => <LayerList groups={[{ id: "g", name, locked: false, hidden: false }]}
    layers={[layer({ id: "l", group: "g" })]} selection={[]} readOnly={false} onGroupMeta={vi.fn()} onPick={vi.fn()}
    onPatch={vi.fn()} onMove={vi.fn()} onDuplicate={vi.fn()} onRemove={vi.fn()} />;
  const view = render(renderGroup("Before"));
  view.rerender(renderGroup("After"));
  expect(screen.getByRole("textbox", { name: /Name of group/ })).toHaveValue("After");
});

it("flushes a queued design edit when the editor closes", async () => {
  vi.useFakeTimers();
  try {
    const working = renderHook(() => useCardDesign(design, true), { wrapper: provider() });
    act(() => working.result.current.update(current => ({ ...current, mono: true })));
    expect(request.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === "PUT")).toHaveLength(0);
    working.unmount();
    await act(async () => vi.advanceTimersByTimeAsync(0));
    const call = request.mock.calls.find(([, init]) => (init as RequestInit | undefined)?.method === "PUT");
    expect(call?.[0]).toBe("/admin/card-designs/1");
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toMatchObject({ revision: 5, document: { mono: true } });
  } finally { vi.useRealTimers(); }
});

it("shows the full ICU merge tag in the preflight hint", () => {
  expect(preflight(doc([]), "member_cards").find(issue => issue.id === "no-name")?.message).toContain("{{name}}");
});

it("returns an out-of-range numeric draft to the unchanged limit", async () => {
  render(<NumberInput label="Size" value={10} min={0} max={10} onChange={vi.fn()} />);
  const input = screen.getByRole("spinbutton", { name: "Size" });
  fireEvent.change(input, { target: { value: "50" } });
  fireEvent.blur(input);
  await waitFor(() => expect(input).toHaveValue(10));
});

it("keeps both initials and whole Unicode characters in photo placeholders", () => {
  const photo = layer({ kind: "photo" });
  const view = render(<PhotoLayerView layer={photo} px={1} values={{ name: " Asha Nair" }} mono={false} photo={null} />);
  expect(screen.getByText("AN")).toBeVisible();
  view.rerender(<PhotoLayerView layer={photo} px={1} values={{ name: "\u{20BB7}a b" }} mono={false} photo={null} />);
  expect(screen.getByText("\u{20BB7}B")).toBeVisible();
});

it("names picture actions and initially mounts no more than one screen of thumbnails", async () => {
  const assets = Array.from({ length: 200 }, (_, index) => ({
    asset_id: String(index), kind: "image", width_px: 100 + index, height_px: 60, size_bytes: 100,
    created_at: "2026-12-01T00:00:00Z", mean_colour: "#FFFFFF",
  } satisfies CardLibraryAsset));
  const load = vi.fn(async (id: string) => "/asset/" + id);
  request.mockResolvedValueOnce({ count: 200, next: "/next", previous: null, results: assets.slice(0, 24) });
  render(<StudioAssetsProvider value={{ load, upload: vi.fn() }}>
    <AssetLibrary designId={1} side={doc([]).front} stock="a6-portrait" readOnly={false}
      onBackground={vi.fn()} onAdd={vi.fn()} onAssetColour={vi.fn()} />
  </StudioAssetsProvider>, { wrapper: provider() });
  await screen.findByRole("button", { name: "Show more" });
  const deleteButtons = screen.getAllByRole("button", { name: /Delete… Picture/ });
  expect(deleteButtons).toHaveLength(24);
  expect(new Set(deleteButtons.map(button => button.getAttribute("aria-label"))).size).toBe(24);
  expect(load).toHaveBeenCalledTimes(24);
});

it("prevents browser zoom only when canvas zoom handles the wheel gesture", () => {
  const onZoom = vi.fn();
  const view = render(<CardCanvas side={doc([]).front} designId={1} values={{}} mono={false} stock="cr80-landscape" selection={[]}
    gridMm={1} showGrid={false} zoom={1} onSelect={vi.fn()} onPatch={vi.fn()} onCheckpoint={vi.fn()} onZoom={onZoom} readOnly={false} label="Card" />);
  const viewport = view.container.querySelector("[data-card-viewport]")!;
  expect(fireEvent.wheel(viewport, { deltaY: -5 })).toBe(true);
  expect(onZoom).not.toHaveBeenCalled();
  expect(fireEvent.wheel(viewport, { deltaY: -5, ctrlKey: true })).toBe(false);
  expect(onZoom).toHaveBeenCalledExactlyOnceWith(1.1);
});

it("can dismiss the sampler with Escape when loading its bitmap fails", async () => {
  const close = vi.fn();
  render(<CardSampler proof={async () => { throw new Error("Proof unavailable"); }} onClose={close} onPick={vi.fn()} />);
  const dialog = screen.getByRole("dialog", { name: "Pick a colour from the card" });
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("The card preview could not be loaded.");
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(close).toHaveBeenCalledOnce();
});

