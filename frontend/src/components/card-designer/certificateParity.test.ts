import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { render, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PT_TO_MM } from "./cardGeometry";
import type { CardDocument, Layer } from "./cardTypes";
import { SealLayerView, SignatureLayerView, SEAL_GEOMETRY, SIGNATURE_FRACTIONS, sealPoints, signatureCells } from "./layerViewsCertificate";
import { useCardFonts } from "./useCardFonts";

const { staffRequestBlob } = vi.hoisted(() => ({ staffRequestBlob: vi.fn<(path: string) => Promise<Blob>>() }));
vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequestBlob }));

vi.mock("./textFit", async (importOriginal) => ({
  ...await importOriginal<typeof import("./textFit")>(),
  canvasMeasure: () => (text: string, pt: number) => [...text].length * (text === "W" ? 0.8 : 0.5) * pt,
}));

type Cell = { offset: number; width: number };
type Case =
  | { id: string; kind: "signature_row"; input: { width_mm: number; gap_mm: number; count: number }; expected: { cells: Cell[] } }
  | { id: string; kind: "signature_fractions" | "seal"; expected: Record<string, number> }
  | { id: string; kind: "template" };
const { cases } = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/certificate_plan_cases.json"),
  "utf8")) as { cases: Case[] };
const { font_fallback: fallback } = JSON.parse(readFileSync(resolve(__dirname,
  "../../../../backend/apps/card_designs/fixtures/render_parity_cases.json"), "utf8")) as {
  font_fallback: { manifest: unknown; cases: { id: string; text: string; primary: [number, number][]; expected: string[] }[] };
};

const layer = (extra: Partial<Layer> = {}): Layer => ({ id: "certificate-layer", kind: "signature", name: "", x_mm: 0, y_mm: 0,
  w_mm: 40, h_mm: 28, opacity: 100, rotation: 0, locked: false, hidden: false, ...extra });

describe("certificate_plan_cases.json", () => {
  it("uses the event-scoped draft font path and loads only subsets for the merged recipient name", async () => {
    const draft = fallback.cases.find(({ id }) => id === "certificate-draft")!;
    const eventPath = "/admin/events/42/certificate-template/";
    const fontPath = `${eventPath}?font=noto-sans-jp&weight=700`;
    const manifestPath = `${eventPath}?font=canvas-fallback&weight=0`;
    const subsetPaths = draft.expected.map((id) => `${eventPath}?subset=${id}&font=canvas-fallback&weight=0`);
    staffRequestBlob.mockImplementation(async (path) => ({
      arrayBuffer: async () => new ArrayBuffer(8),
      text: async () => JSON.stringify(path === manifestPath ? fallback.manifest : { ranges: draft.primary }),
    }) as Blob);
    const previousFonts = Object.getOwnPropertyDescriptor(document, "fonts");
    const fonts = Object.assign(new EventTarget(), { add: vi.fn() });
    Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
    const Font = vi.fn();
    vi.stubGlobal("FontFace", class {
      constructor(...args: ConstructorParameters<typeof FontFace>) { Font(...args); }
      async load() { return this; }
    });
    const layers = [layer({ kind: "text", text: "{{name}}", font_family: "Noto Sans JP", font_weight: 700 })];
    const documents = [{ front: { layers }, back: { layers: [] } } as unknown as CardDocument];
    const hook = renderHook(({ name }) => useCardFonts(0, documents, { name }, 42), { initialProps: { name: "Alex" } });
    try {
      expect(staffRequestBlob.mock.calls.flat()).toEqual([fontPath]);
      hook.rerender({ name: draft.text });
      await waitFor(() => expect(fonts.add).toHaveBeenCalledTimes(1 + draft.expected.length));
      expect(staffRequestBlob.mock.calls.flat().sort()).toEqual([fontPath,
        `${eventPath}?coverage=true&font=noto-sans-jp&weight=700`, manifestPath, ...subsetPaths].sort());
      expect(Font.mock.calls.slice(1)).toEqual(draft.expected.map(() => ["SW Card CJK bold", expect.any(ArrayBuffer),
        { weight: "100 900", unicodeRange: expect.stringContaining("U+") }]));
    } finally {
      hook.unmount();
      vi.unstubAllGlobals();
      if (previousFonts) Object.defineProperty(document, "fonts", previousFonts);
      else Reflect.deleteProperty(document, "fonts");
      staffRequestBlob.mockReset();
    }
  });

  it("covers signature rows, signature fractions, and seal geometry", () => {
    expect([...new Set(cases.map((item) => item.kind))].sort()).toEqual(["seal", "signature_fractions", "signature_row", "template"]);
  });
  for (const item of cases) {
    if (item.kind === "signature_row") {
      it(item.id, () => {
        const { width_mm, gap_mm, count } = item.input;
        const cells = signatureCells(width_mm, gap_mm, count);
        expect(cells).toHaveLength(item.expected.cells.length);
        cells.forEach((cell, index) => {
          expect(cell.offset).toBeCloseTo(item.expected.cells[index].offset, 3);
          expect(cell.width).toBeCloseTo(item.expected.cells[index].width, 3);
        });
      });
    } else if (item.kind === "signature_fractions") {
      it(item.id, () => {
        const { image, rule, title_top, rule_inset } = SIGNATURE_FRACTIONS;
        // The legacy "name" fixture key is the end of the name band and start of the title.
        expect({ image, rule, name: title_top, rule_inset }).toEqual(item.expected);
      });
    } else if (item.kind === "seal") {
      it(item.id, () => expect(SEAL_GEOMETRY).toMatchObject(item.expected));
    }
  }

  it("uses the default gap, skips absent slots, and positions the signature bands", () => {
    const signature = layer({ kind: "signature_row", slots: [1, 2, 3], font_size_pt: 10 });
    const px = 5, height = signature.h_mm * px;
    const { container } = render(createElement(SignatureLayerView, { layer: signature, px, mono: false,
      values: { signatory_1_name: "Priya", signatory_1_title: "Director", signatory_3_name: "Fathima" } }));
    const cells = [...container.firstElementChild!.children] as HTMLElement[];
    expect(cells.map((cell) => [parseFloat(cell.style.left), parseFloat(cell.style.width)])).toEqual([[0, 80], [120, 80]]);
    const first = cells[0];
    const rule = first.querySelector("line")!;
    expect(rule.getAttribute("x1")).toBe("8%");
    expect(rule.getAttribute("x2")).toBe("92%");
    expect(Number(rule.getAttribute("y1"))).toBeCloseTo(height * SIGNATURE_FRACTIONS.rule);
    const [name, title] = [...first.querySelectorAll("text")];
    expect([name.textContent, title.textContent]).toEqual(["Priya", "Director"]);
    expect(Number(name.parentElement!.getAttribute("height"))).toBeCloseTo(height * SIGNATURE_FRACTIONS.name_height);
    expect(parseFloat((name.parentElement!.parentElement as HTMLElement).style.top)).toBeCloseTo(height * SIGNATURE_FRACTIONS.name_top);
    expect(parseFloat((title.parentElement!.parentElement as HTMLElement).style.top)).toBeCloseTo(height * SIGNATURE_FRACTIONS.title_top);
    expect((title.parentElement as unknown as SVGSVGElement).style.fontWeight).toBe("400");
    expect(parseFloat((title.parentElement as unknown as SVGSVGElement).style.fontSize)).toBeCloseTo(8 * PT_TO_MM * px);
  });

  it("centres the seal in a rectangular box, and merges and styles its label", () => {
    const seal = { ...layer({ kind: "seal", style: "ring", fill: null, stroke: "#142C2A", stroke_mm: 1,
      label: "{{first_name}} {{missing}} {{blood_group}}" }),
      label_style: { font_family: "Outfit", font_weight: 600, font_size_pt: 10, colour: "#006E63" } };
    const values = { name: "Priya Raman", blood_group: "A+" };
    const draw = (row: Layer) => createElement(SealLayerView, { layer: row, px: 5, mono: false, values });
    const { container, rerender } = render(draw(seal));
    const [outer, inner] = [...container.querySelectorAll("circle")];
    expect([outer.getAttribute("cx"), outer.getAttribute("cy"), inner.getAttribute("cx"), inner.getAttribute("cy")])
      .toEqual(["20", "14", "20", "14"]);
    expect(Number(outer.getAttribute("r"))).toBeCloseTo(14 * SEAL_GEOMETRY.ring_circle_radius - 0.5);
    expect(Number(inner.getAttribute("r"))).toBeCloseTo(14 * SEAL_GEOMETRY.inner_ring_radius);
    expect(inner.getAttribute("stroke-width")).toBe("0.5");
    expect(outer.parentElement!.getAttribute("fill")).toBe("none");
    const label = container.querySelector("text")!;
    expect(label.textContent?.trim()).toBe("Priya");
    expect(label.parentElement!.getAttribute("fill")).toBe("#006E63");
    expect((label.parentElement as unknown as SVGSVGElement).style.fontWeight).toBe("600");
    rerender(draw({ ...seal, stroke: null } as Layer));
    expect(container.querySelectorAll("circle")).toHaveLength(1);
    expect(container.querySelector("circle")?.parentElement?.getAttribute("stroke")).toBe("none");
  });

  it("uses the server's star and scallop vertices clockwise from twelve o'clock", () => {
    const cx = 20, cy = 14, r = 12;
    const star = sealPoints("star", cx, cy, r);
    const rosette = sealPoints("scallop", cx, cy, r);
    expect(star).toHaveLength(24);
    expect(rosette).toHaveLength(480);
    expect(star[0]).toEqual([cx, cy - r]);
    expect(rosette[0]).toEqual([cx, cy - r]);
    expect(Math.hypot(star[1][0] - cx, star[1][1] - cy)).toBeCloseTo(r * SEAL_GEOMETRY.star_inner);
    expect(Math.hypot(rosette[10][0] - cx, rosette[10][1] - cy))
      .toBeCloseTo(r * (SEAL_GEOMETRY.scallop_base - SEAL_GEOMETRY.scallop_amplitude));
  });

  it("shrinks and centres a long ring inscription across the 300-degree span", () => {
    const count = 40, g = SEAL_GEOMETRY;
    const seal = layer({ kind: "seal", w_mm: 110, h_mm: 100, fill: "#DFFF8F", ring_text: "W".repeat(count) });
    const { container } = render(createElement(SealLayerView, { layer: seal, px: 5, mono: false, values: {} }));
    const textPaths = container.querySelectorAll("textPath");
    expect(textPaths).toHaveLength(1);
    const [textPath] = textPaths;
    expect(textPath.textContent).toBe(seal.ring_text);
    const text = textPath.parentElement!;
    const sizeMm = Number(text.parentElement!.getAttribute("font-size"));
    const radius = 50 * g.ring_text_radius;
    const inDegrees = (size: number) => 180 / Math.PI * count * 0.8 * size / radius;
    const stepMm = g.ring_text_step_pt * PT_TO_MM;
    const initialSizeMm = Math.max(g.min_ring_text_pt * PT_TO_MM, radius * g.ring_text_size_of_ring_radius);
    const steps = Math.ceil((inDegrees(initialSizeMm) - g.ring_text_max_degrees) / inDegrees(stepMm));
    const expectedSizeMm = initialSizeMm - steps * stepMm;
    expect(sizeMm).toBeCloseTo(expectedSizeMm, 8);
    expect(inDegrees(sizeMm)).toBeLessThanOrEqual(g.ring_text_max_degrees);
    expect(inDegrees(sizeMm + stepMm)).toBeGreaterThan(g.ring_text_max_degrees);
    expect(Number(text.getAttribute("textLength"))).toBeCloseTo(count * 0.8 * expectedSizeMm, 8);
    expect(Number(text.getAttribute("dy"))).toBeCloseTo(expectedSizeMm * g.ring_baseline_shift, 8);

    const path = container.querySelector("defs path")!;
    expect(textPath.getAttribute("href")).toBe(`#${path.id}`);
    expect(parseFloat(textPath.getAttribute("startOffset") ?? "0")).toBe(0);
    const [, startX, startY] = path.getAttribute("d")!.split(/\s+/);
    const dx = Number(startX) - seal.w_mm / 2, dy = seal.h_mm / 2 - Number(startY);
    expect(Math.hypot(dx, dy)).toBeCloseTo(radius, 8);
    expect(Math.atan2(dx, dy) * 180 / Math.PI).toBeCloseTo(-inDegrees(expectedSizeMm) / 2, 8);
  });
});
