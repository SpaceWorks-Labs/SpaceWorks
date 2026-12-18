// Lane L2: document colours and "replace this colour everywhere" over BOTH sides: the walker covers every path of the
// backend registry (colour_paths.json), replace is exact, and the panel does it in one edit.
import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { ColourPanel } from "./ColourPanel";
import type { CardDocument, Layer } from "./cardTypes";
import { collectColours, SIDE_COLOUR_PATHS, WATERMARK_PATH } from "./documentColours";
import { doc, layer } from "./designerFixtures.test";
import { replaceColour } from "./replaceColour";
import type { PanelProps } from "./studioRegistry/types";

const registry = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/colour_paths.json"), "utf-8")) as
  { paths: string[]; layer_kinds: Record<string, string[]> };

const RED = "#AA0000", BLUE = "#0000BB";
const stops = [{ colour: RED, at: 0, alpha_pct: 100 }, { colour: "#FFFFFF", at: 100, alpha_pct: 100 }];
const gradient = { type: "linear" as const, angle_deg: 90, stops };
const pattern = { kind: "dots" as const, colour: RED, scale_mm: 4 };

/** Every layer kind that can carry a colour, each carrying RED in every path it owns. */
const sink = (): Layer[] => [
  layer({ kind: "text", colour: RED, stroke: { colour: RED, width_pt: 1 }, shadow: { dx_mm: 0, dy_mm: 0, blur_mm: 0, colour: RED, opacity_pct: 50 },
    highlight: { colour: RED, pad_x_mm: 1, pad_y_mm: 1, radius_mm: 0 }, underline: { colour: RED, thickness_pt: 1, offset_pt: 1 },
    spans: [{ text: "a", colour: RED }] }),
  layer({ kind: "perforation", colour: RED }), layer({ kind: "icon", colour: RED }),
  layer({ kind: "shape", fill: RED, stroke: RED, fill_gradient: gradient, shadow: { dx_mm: 0, dy_mm: 0, blur_mm: 0, colour: RED, opacity_pct: 50 }, pattern }),
  layer({ kind: "band", fill: RED, fill_gradient: gradient, pattern, shadow: { dx_mm: 0, dy_mm: 0, blur_mm: 0, colour: RED, opacity_pct: 50 } }),
  layer({ kind: "image", outline: { colour: RED, width_mm: 1 }, duotone_dark: RED, duotone_light: RED }),
  layer({ kind: "photo", outline: { colour: RED, width_mm: 1 }, duotone_dark: RED, duotone_light: RED }),
  layer({ kind: "seal", fill: RED, stroke: RED, ring_text_colour: RED, label_style: { colour: RED } } as Partial<Layer>),
  layer({ kind: "signature", colour: RED, rule: { colour: RED, width_pt: 1 } }),
];

const kitchenSink = (): CardDocument => {
  const side = (layers: Layer[]) => ({ ...doc([]).front, layers, pattern, overlay: gradient,
    background: { kind: "gradient" as const, ...gradient } });
  return { ...doc([], [], { version: 3, back_enabled: true }), front: side(sink()), back: side(sink()),
    watermark: { kind: "text", text: "x", asset_id: null, opacity_pct: 10, angle_deg: 0, colour: RED } };
};

describe("the colour walker", () => {
  it("lists exactly the backend registry's side paths and kinds", () => {
    const side = registry.paths.filter((path) => path.startsWith("front.")).map((path) => path.slice("front.".length)).sort();
    expect(Object.keys(SIDE_COLOUR_PATHS).sort()).toEqual(side);
    expect(registry.paths).toContain(WATERMARK_PATH);
    for (const [path, kinds] of Object.entries(SIDE_COLOUR_PATHS)) {
      if (kinds.length) expect([...registry.layer_kinds[`front.${path}`]].sort()).toEqual([...kinds].sort());
    }
  });

  it("reaches every registry path on both sides and the watermark", () => {
    const found = collectColours(kitchenSink());
    expect(found[0].hex).toBe(RED);
    const reached = new Set(found[0].where.map((item) => `${item.side}:${item.path}`));
    for (const path of registry.paths) {
      const key = path === WATERMARK_PATH ? `watermark:${path}` : `${path.split(".")[0]}:${path.slice(path.indexOf(".") + 1)}`;
      if (path === "front.background.fallback" || path === "back.background.fallback") continue; // image backgrounds only
      if (path.endsWith("background.colour")) continue; // a gradient background in this sink
      expect(reached.has(key), path).toBe(true);
    }
  });

  it("finds the colours of a colour background and an image background's fallback", () => {
    const flat = { ...doc([]), front: { ...doc([]).front, background: { kind: "colour" as const, colour: BLUE } },
      back: { ...doc([]).back, background: { kind: "image" as const, asset_id: "a", fit: "cover" as const, dim_pct: 0, fallback: RED } }, back_enabled: true };
    expect(collectColours(flat).map((item) => item.hex).sort()).toEqual([BLUE, RED]);
  });
});

describe("replace this colour everywhere", () => {
  it("replaces every occurrence on both sides, the overlay, patterns and the watermark, and nothing else", () => {
    const before = kitchenSink();
    const { document: after, changed } = replaceColour(before, RED.toLowerCase(), BLUE);
    expect(changed).toBeGreaterThan(30);
    expect(JSON.stringify(after)).not.toContain(RED);
    expect(collectColours(after).find((item) => item.hex === RED)).toBeUndefined();
    expect(collectColours(after).find((item) => item.hex === BLUE)?.count).toBe(changed);
    expect(JSON.stringify(before)).toContain(RED); // the input is untouched
    expect(JSON.stringify(after).split(BLUE).join(RED)).toBe(JSON.stringify(before));
  });

  it("can stay on one side or on chosen layers, and is a no-op for the same colour or a bad one", () => {
    const before = kitchenSink();
    const front = replaceColour(before, RED, BLUE, { side: "front" }).document;
    expect(JSON.stringify(front.front)).not.toContain(RED);
    expect(front.back).toBe(before.back);
    expect(front.watermark.colour).toBe(RED);
    const one = before.front.layers[3];
    const picked = replaceColour(before, RED, BLUE, { side: "front", layerIds: [one.id] }).document;
    expect(picked.front.layers[3].fill).toBe(BLUE);
    expect(picked.front.layers[4].fill).toBe(RED);
    expect(picked.front.pattern?.colour).toBe(RED);
    expect(replaceColour(before, RED, RED).document).toBe(before);
    expect(replaceColour(before, RED, "blue").changed).toBe(0);
  });

  it("keeps the identity of everything it did not change", () => {
    const before = kitchenSink();
    const after = replaceColour(before, "#123456", BLUE).document;
    expect(after).toBe(before);
  });
});

const panelProps = (document: CardDocument, update: PanelProps["update"]): PanelProps => ({
  design: { id: 0, answer_fields: [], domain: "member_cards" }, document, sideName: "back", selection: [], editing: {} as PanelProps["editing"],
  update, values: {}, readOnly: false, onAssetColour: () => undefined });

describe("the Colours panel", () => {
  it("lists the colours of both sides and replaces one in a single edit", () => {
    const update = vi.fn((change: (current: CardDocument) => CardDocument) => change(kitchenSink()));
    render(<ColourPanel {...panelProps(kitchenSink(), update)} />);
    fireEvent.click(screen.getByRole("button", { name: new RegExp(RED) }));
    fireEvent.change(screen.getByLabelText("New colour hex"), { target: { value: BLUE } });
    fireEvent.click(screen.getByRole("button", { name: "Replace everywhere" }));
    expect(update).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status").textContent).toMatch(/Replaced \d+ uses/);
  });
});
