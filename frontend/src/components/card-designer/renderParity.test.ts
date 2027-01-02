import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CardCanvas } from "./CardCanvas";
import { CardLayerView } from "./CardLayerView";
import { CanvasFrame } from "./CanvasFrame";
import { CanvasLayerItem } from "./CanvasLayerItem";
import { WatermarkView } from "./WatermarkView";
import { SAFE_AREA_MM, STOCKS, PT_TO_MM, qrMinimum } from "./cardGeometry";
import type { CardDocument, GradientSpec, Layer, Side, Watermark } from "./cardTypes";
import { neededSubsets } from "./fontLoader";
import { SIGNATURE_FRACTIONS, SEAL_GEOMETRY } from "./layerViewsCertificate";
import { preflight } from "./preflight";
import { gradientCss, radialCircle } from "./studioMath";
import { cardTextBaselines, fitText, lineBoxBaseline, type Measure } from "./textFit";

vi.mock("./textFit", async (importOriginal) => ({
  ...await importOriginal<typeof import("./textFit")>(),
  canvasMeasure: () => (text: string, pt: number) => [...text].length * 0.5 * pt,
}));

type Pair = [number, number];
type WatermarkCase = { stock: string; input: Watermark; size_mm: number; baseline_below_center_mm: number;
  pdf_rotation: number; opacity: number };
type TextCase = {
  id: string; text: string; box_pt: Pair;
  style: Pick<Layer, "valign"> & { font_family: string; font_weight: number; font_size_pt: number;
    align: "left"; line_height: number; shrink_to_fit: boolean };
  expected: { size_pt: number; lines: string[]; baselines_pt: number[] };
};
const fixture = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/render_parity_cases.json"),
  "utf8")) as {
  stocks: Record<string, { size_mm: Pair; qr_min: number; safe_mm: number }>;
  layer_boxes: { stock: string; input: Partial<Layer>; center_mm: Pair; pdf_rotation: number }[];
  text_fit: TextCase[];
  radial: { stock: string; radius_pct: number; px_per_mm: number; center_mm: Pair; radius_mm: number; radius_px: number };
  print_export: { stock: string; bleed_mm: number; px_per_mm: number; bleed_band_px: Pair };
  qr_preview: { box: Pair; grid: number; quiet: number; rows: string[] };
  signature: typeof SIGNATURE_FRACTIONS;
  seal: typeof SEAL_GEOMETRY;
  watermark: WatermarkCase;
  watermark_cjk: WatermarkCase;
  font_fallback: { manifest: Record<"regular" | "bold", { id: string; ranges: Pair[] }[]>;
    cases: { id: string; text: string; primary: Pair[]; weight: number; expected: string[] }[] };
};

const layer = (extra: Partial<Layer> = {}): Layer => ({ id: "parity", kind: "text", name: "", x_mm: 4, y_mm: 10, w_mm: 20, h_mm: 10,
  rotation: 0, opacity: 100, locked: false, hidden: false, colour: "#142C2A", ...extra });
const side = ([width, height]: Pair, layers: Layer[] = []): Side => ({ page_width_mm: width, page_height_mm: height,
  background: { kind: "colour", colour: "#FFFFFF" }, layers });
const measure: Measure = (text, size) => [...text].length * 0.5 * size;
const noop = () => {};

describe("physical render parity", () => {
  it("matches every named stock, QR minimum and default safe area", () => {
    const presets = STOCKS.filter((stock) => stock.key !== "custom");
    expect(presets.map((stock) => stock.key).sort()).toEqual(Object.keys(fixture.stocks).sort());
    for (const stock of presets) {
      expect({ size_mm: [stock.width, stock.height], qr_min: qrMinimum(stock.key), safe_mm: SAFE_AREA_MM })
        .toEqual(fixture.stocks[stock.key]);
    }
  });

  it("checks the configured safe area without changing the stock default", () => {
    const stock = "cr80-landscape", preset = fixture.stocks[stock], face = side(preset.size_mm, [layer()]);
    const document: CardDocument = { stock, version: 3, mono: false, back_enabled: false, front: face, back: side(preset.size_mm),
      watermark: { kind: "none", colour: "#000000", text: "", asset_id: null, opacity_pct: 10, angle_deg: 0 } };
    expect(preflight(document, "member_cards").filter((issue) => issue.id.startsWith("safe:"))).toEqual([]);
    const guides = { safe_mm: preset.safe_mm + 2, bleed_mm: 0, margin_mm: 0, rulers: [], punch_slot: null };
    expect(preflight({ ...document, guides }, "member_cards").filter((issue) => issue.id.startsWith("safe:"))
      .map(({ id, severity }) => [id, severity])).toEqual([["safe:front:parity", "warn"]]);
  });

  it("draws rectangular trim on every stock", () => {
    for (const [stock, preset] of Object.entries(fixture.stocks)) {
      const view = render(createElement(CardCanvas, { side: side(preset.size_mm), stock, selection: [], mono: false, values: {},
        designId: 0, gridMm: 1, showGrid: false, zoom: 1, readOnly: true, label: stock, onSelect: noop,
        onPatch: noop, onCheckpoint: noop }));
      const canvas = view.container.querySelector<HTMLElement>("[data-card-canvas]")!;
      expect(canvas.className).not.toMatch(/rounded/);
      expect(canvas.style.borderRadius).toBe("");
      view.unmount();
    }
  });

  it("rotates the layer around the same centre, with a top-left coordinate system", () => {
    for (const item of fixture.layer_boxes) {
      const px = 5;
      const { getByRole } = render(createElement(CanvasLayerItem, { layer: layer(item.input), px, values: {}, designId: 0,
        mono: false, selected: false, handles: false, readOnly: true, group: null, hintId: "", onBegin: noop, onFocus: noop }));
      const style = getByRole("button").style;
      // CSS's initial transform-origin for a div is the centre of its border box.
      expect(style.transformOrigin || "50% 50%").toBe("50% 50%");
      expect([(parseFloat(style.left) + parseFloat(style.width) / 2) / px,
        (parseFloat(style.top) + parseFloat(style.height) / 2) / px]).toEqual(item.center_mm);
      expect(style.transform).toBe(`rotate(${-item.pdf_rotation}deg)`);
    }
  });

  for (const item of fixture.text_fit) {
    it(`lays out plain text and draws its baselines: ${item.id}`, () => {
      const [w, h] = item.box_pt;
      const style = item.style;
      const result = fitText(item.text, { family: style.font_family, weight: style.font_weight, sizePt: style.font_size_pt,
        lineHeight: style.line_height, trackingPt: 0, shrink: style.shrink_to_fit }, w, h, measure);
      expect(result.sizePt).toBe(item.expected.size_pt);
      expect(result.lines).toEqual(item.expected.lines);
      const baselines = cardTextBaselines(result.sizePt, style.line_height, result.lines.length, h, style.valign);
      const { container } = render(createElement(CardLayerView, { layer: layer({ ...style, text: item.text, w_mm: w * PT_TO_MM,
        h_mm: h * PT_TO_MM }), px: 5, values: {}, designId: 0, mono: false }));
      const drawn = [...container.querySelectorAll<HTMLDivElement>('div[dir="auto"]')];
      expect(drawn.map((line) => line.textContent)).toEqual(item.expected.lines);
      const pxPerPt = 5 * PT_TO_MM;
      const { fontFamily, fontWeight } = drawn[0].parentElement!.style;
      const baselineOffset = lineBoxBaseline(item.expected.size_pt * pxPerPt, fontFamily, fontWeight);
      item.expected.baselines_pt.forEach((baseline, i) => {
        expect(baselines.first + i * baselines.leading).toBeCloseTo(baseline, 8);
        expect(parseFloat(drawn[i].style.top) / pxPerPt).toBeCloseTo(baseline - baselineOffset / pxPerPt, 8);
      });
    });
  }

  it("scales the radial half-diagonal to canvas pixels", () => {
    const { stock, radius_pct, radius_mm, radius_px, px_per_mm, center_mm } = fixture.radial;
    const [w, h] = fixture.stocks[stock].size_mm;
    const circle = radialCircle(50, 50, radius_pct, w, h);
    expect([circle.cx, circle.cy]).toEqual(center_mm);
    expect(circle.r).toBeCloseTo(radius_mm, 7);
    const gradient: GradientSpec = { type: "radial", angle_deg: 0, radius_pct, cx_pct: 50, cy_pct: 50,
      stops: [{ colour: "#000000", at: 0 }, { colour: "#FFFFFF", at: 100 }] };
    for (const overlay of [false, true]) {
      const css = gradientCss(gradient, w, h, overlay, px_per_mm);
      expect(css).toMatch(/^radial-gradient\(circle [\d.]+px at 50% 50%,/);
      expect(Number(css.match(/circle ([\d.]+)px/)?.[1])).toBeCloseTo(radius_px, 7);
    }
  });

  it("draws the bleed band at the same scale as trim", () => {
    const { stock, bleed_mm, px_per_mm, bleed_band_px } = fixture.print_export;
    const [widthMm, heightMm] = fixture.stocks[stock].size_mm;
    const { container } = render(createElement(CanvasFrame, { widthMm, heightMm, px: px_per_mm, bleedMm: bleed_mm,
      rulers: false, children: null }));
    const band = container.querySelector<HTMLElement>("[title]")!;
    expect(parseFloat(band.style.width)).toBeCloseTo(bleed_band_px[0], 8);
    expect(parseFloat(band.style.height)).toBeCloseTo(bleed_band_px[1], 8);
    expect(parseFloat(band.style.left)).toBe(-bleed_mm * px_per_mm);
    expect(parseFloat(band.style.top)).toBe(-bleed_mm * px_per_mm);
  });

  it("matches the centred, four-module quiet zone and every preview QR cell", () => {
    const { box: [w_mm, h_mm], grid, quiet, rows } = fixture.qr_preview;
    const { container } = render(createElement(CardLayerView, { layer: layer({ kind: "verify_qr", w_mm, h_mm }),
      px: 5, values: {}, designId: 0, mono: false }));
    const svg = container.querySelector("svg")!;
    expect(svg.getAttribute("viewBox")).toBe(`0 0 ${grid} ${grid}`);
    expect(svg.getAttribute("preserveAspectRatio")).toBe("xMidYMid meet");
    const cells = [...svg.querySelectorAll("rect")].map((rect) => [Number(rect.getAttribute("x")), Number(rect.getAttribute("y"))]);
    expect(cells.every((point) => point.every((n) => n >= quiet && n < grid - quiet))).toBe(true);
    expect(cells.map(([x, y]) => `${x},${y}`).sort()).toEqual(rows.flatMap((row, y) =>
      [...row].flatMap((value, x) => value === "1" ? [`${x},${y}`] : [])).sort());
  });

  it("matches the shared certificate signature and seal constants", () => {
    expect(SIGNATURE_FRACTIONS).toEqual(fixture.signature);
    expect(SEAL_GEOMETRY).toEqual(fixture.seal);
  });

  it.each(fixture.font_fallback.cases)("loads only missing glyph subsets for $id", ({ text, primary, weight, expected }) => {
    const subsets = fixture.font_fallback.manifest[weight >= 600 ? "bold" : "regular"];
    expect(neededSubsets(text, primary, subsets).map(({ id }) => id)).toEqual(expected);
  });

  it.each([fixture.watermark, fixture.watermark_cjk])("uses the printed watermark baseline for $stock", (item) => {
    const px = 5;
    const [widthMm, heightMm] = fixture.stocks[item.stock].size_mm;
    const { getByText } = render(createElement(WatermarkView, { watermark: item.input, widthMm, heightMm, px, mono: false, designId: 0 }));
    const text = getByText(item.input.text);
    expect(text.tagName).toBe("text");
    expect(text.closest("svg")?.getAttribute("width")).toBe(String(widthMm * px));
    expect(text.getAttribute("x")).toBe("0");
    expect(text.getAttribute("text-anchor")).toBe("middle");
    expect(Number(text.getAttribute("font-size"))).toBeCloseTo(item.size_mm, 7);
    expect(Number(text.getAttribute("y"))).toBeCloseTo(item.baseline_below_center_mm, 7);
    expect(text.parentElement?.getAttribute("transform")).toBe(`translate(${widthMm / 2} ${heightMm / 2}) rotate(${-item.pdf_rotation})`);
    expect(Number(text.getAttribute("opacity"))).toBe(item.opacity);
    expect(text.getAttribute("font-family")).toContain("SW Card CJK bold");
  });
});
