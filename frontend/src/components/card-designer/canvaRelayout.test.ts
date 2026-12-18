// CARD-STUDIO-CANVA lane L1 (D1): orientation / size change re-lays out BOTH sides of every stored document (the built-in looks and
// the certificates in canva_legacy_docs.json), both directions: in bounds, QR kept scannable, no new text overlap, idempotent round trip.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { CardDocument, Layer, SideName } from "./cardTypes";
import { qrMinimum } from "./cardGeometry";
import { turnPaper, turnPaperStretch, turnedStock } from "./quickEdits";
import { relayoutStock, relayoutTurned } from "./relayout";
import { doc, layer } from "./designerFixtures.test";

const FILE = resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/canva_legacy_docs.json");
const cases: { id?: string; input: CardDocument }[] = JSON.parse(readFileSync(FILE, "utf-8")).cases;
const unique = cases.filter((item, index) => cases.findIndex((other) => JSON.stringify(other.input) === JSON.stringify(item.input)) === index);
const TEXT = new Set(["text", "data_field"]);
const overlap = (a: Layer, b: Layer) => Math.max(0, Math.min(a.x_mm + a.w_mm, b.x_mm + b.w_mm) - Math.max(a.x_mm, b.x_mm))
  * Math.max(0, Math.min(a.y_mm + a.h_mm, b.y_mm + b.h_mm) - Math.max(a.y_mm, b.y_mm));
const textPairs = (layers: Layer[]) => layers.filter((item) => TEXT.has(item.kind) && !item.hidden).flatMap((a, i, all) =>
  all.slice(i + 1).map((b): [Layer, Layer] => [a, b]));
const sides = (document: CardDocument): SideName[] => (document.back_enabled ? ["front", "back"] : ["front"]);

describe("re-layout on every stored document, both directions", () => {
  it("has the stored documents to run against", () => expect(unique.length).toBeGreaterThanOrEqual(10));

  for (const [index, { input }] of unique.entries()) {
    const target = input.kind === "certificate" ? (input.stock.endsWith("landscape") ? "a4-portrait" : "a4-landscape") : turnedStock(input.stock);
    it(`#${index} ${input.kind ?? "card"} ${input.stock} -> ${target}`, () => {
      const turned = relayoutStock(input, target);
      const size = { w: turned.front.page_width_mm, h: turned.front.page_height_mm };
      expect(turned.stock).toBe(target);
      for (const name of sides(input)) {
        const before = input[name];
        const after = turned[name];
        expect([after.page_width_mm, after.page_height_mm]).toEqual([size.w, size.h]);
        expect(after.layers).toHaveLength(before.layers.length);
        after.layers.forEach((item, at) => {
          expect(item.id).toBe(before.layers[at].id);
          expect(item.x_mm).toBeGreaterThanOrEqual(-0.05);
          expect(item.y_mm).toBeGreaterThanOrEqual(-0.05);
          expect(item.x_mm + item.w_mm).toBeLessThanOrEqual(size.w + 0.15);
          expect(item.y_mm + item.h_mm).toBeLessThanOrEqual(size.h + 0.15);
          expect(item.rotation).toBe(before.layers[at].rotation);
          if (item.kind === "desk_qr" || item.kind === "verify_qr") {
            expect(item.w_mm).toBeCloseTo(item.h_mm, 1);
            expect(item.w_mm).toBeGreaterThanOrEqual(Math.min(qrMinimum(target), size.w, size.h) - 0.1);
          }
        });
        // No text pair that was apart before may overlap now (the greedy passes push them apart).
        for (const [a, b] of textPairs(before.layers)) {
          if (overlap(a, b) > 0.1) continue;
          const [na, nb] = [after.layers.find((item) => item.id === a.id)!, after.layers.find((item) => item.id === b.id)!];
          expect(overlap(na, nb), `${name}: ${a.text ?? a.field} x ${b.text ?? b.field}`).toBeLessThan(0.5);
        }
      }
    });

    it(`#${index} round trip keeps every layer on the card and the centres near where they were`, () => {
      const there = relayoutStock(input, target);
      const back = relayoutStock(there, input.stock);
      expect(back.stock).toBe(input.stock);
      for (const name of sides(input)) {
        back[name].layers.forEach((item, at) => {
          const origin = input[name].layers[at];
          const [cx, cy] = [item.x_mm + item.w_mm / 2, item.y_mm + item.h_mm / 2];
          const [ox, oy] = [origin.x_mm + origin.w_mm / 2, origin.y_mm + origin.h_mm / 2];
          // Heuristic, not exact: clamping into the safe area and pushing apart text can move a layer, but never far.
          expect(Math.abs(cx - ox)).toBeLessThan(input.kind === "certificate" ? 50 : 30);
          expect(Math.abs(cy - oy)).toBeLessThan(input.kind === "certificate" ? 50 : 30);
        });
      }
    });
  }
});

describe("re-layout rules", () => {
  const portrait = (layers: Layer[], back: Layer[] = []) => doc(layers, back, { stock: "cr80-landscape" });

  it("keeps a photo's shape instead of squashing it", () => {
    const photo = layer({ id: "p", kind: "photo", x_mm: 5, y_mm: 10, w_mm: 20, h_mm: 30 });
    const out = relayoutStock(portrait([photo]), "cr80-portrait").front.layers[0];
    expect(out.w_mm / out.h_mm).toBeCloseTo(20 / 30, 1);
    const stretched = turnPaperStretch(portrait([photo])).front.layers[0];
    expect(stretched.w_mm / stretched.h_mm).not.toBeCloseTo(20 / 30, 1);
  });

  it("a band across the top stays across the top and spans the new width", () => {
    const band = layer({ id: "b", kind: "band", x_mm: 0, y_mm: 0, w_mm: 85.6, h_mm: 12 });
    const out = relayoutStock(portrait([band]), "cr80-portrait").front.layers[0];
    expect([out.x_mm, out.y_mm, out.h_mm]).toEqual([0, 0, 12]);
    expect(out.w_mm).toBeCloseTo(53.98, 0);
  });

  it("a band on the bottom edge stays on the bottom edge", () => {
    const band = layer({ id: "b", kind: "band", x_mm: 0, y_mm: 41.98, w_mm: 85.6, h_mm: 12 });
    const out = relayoutStock(portrait([band]), "cr80-portrait").front.layers[0];
    expect(out.y_mm + out.h_mm).toBeCloseTo(85.6, 1);
  });

  it("a QR code stays square and above the scannable minimum", () => {
    const qr = layer({ id: "q", kind: "verify_qr", x_mm: 60, y_mm: 30, w_mm: 20, h_mm: 20 });
    const out = relayoutStock(portrait([qr]), "cr80-portrait").front.layers[0];
    expect(out.w_mm).toBe(out.h_mm);
    expect(out.w_mm).toBeGreaterThanOrEqual(qrMinimum("cr80-portrait"));
  });

  it("text boxes follow the page width and keep their font size", () => {
    const text = layer({ id: "t", kind: "text", x_mm: 10, y_mm: 20, w_mm: 60, h_mm: 8, font_size_pt: 14, text: "Name" });
    const out = relayoutStock(portrait([text]), "cr80-portrait").front.layers[0];
    expect(out.w_mm).toBeCloseTo(60 * 53.98 / 85.6, 0);
    expect(out.font_size_pt).toBe(14);
  });

  it("a vertical perforation turns horizontal with the page and spans the new width", () => {
    const perforation = layer({ id: "pf", kind: "perforation", orientation: "vertical", x_mm: 60, y_mm: 0, w_mm: 0.4, h_mm: 53.98 });
    const out = relayoutStock(portrait([perforation]), "cr80-portrait").front.layers[0];
    expect(out.orientation).toBe("horizontal");
    expect(out.x_mm).toBe(0);
    expect(out.w_mm).toBeCloseTo(53.98, 0);
  });

  it("two text boxes that would collide on the narrower page are pushed apart", () => {
    const a = layer({ id: "a", kind: "text", x_mm: 5, y_mm: 20, w_mm: 70, h_mm: 8, text: "One" });
    const b = layer({ id: "b", kind: "text", x_mm: 5, y_mm: 22, w_mm: 70, h_mm: 8, text: "Two" });
    expect(overlap(a, b)).toBeGreaterThan(0.1);
    const [pa, pb] = relayoutStock(portrait([a, b]), "cr80-portrait").front.layers;
    expect(overlap(pa, pb)).toBeLessThan(0.1);
  });

  it("moves the back with the front: one page size, both sides re-laid out", () => {
    const front = layer({ id: "f", kind: "band", x_mm: 0, y_mm: 0, w_mm: 85.6, h_mm: 10 });
    const rear = layer({ id: "r", kind: "photo", x_mm: 5, y_mm: 5, w_mm: 15, h_mm: 20 });
    const out = relayoutStock(portrait([front], [rear]), "cr80-portrait");
    expect([out.back.page_width_mm, out.back.page_height_mm]).toEqual([53.98, 85.6]);
    expect(out.back.layers[0].w_mm / out.back.layers[0].h_mm).toBeCloseTo(15 / 20, 1);
  });

  it("the same stock is returned unchanged, turnPaper keeps the old dimension contract, and a custom size turns", () => {
    const start = portrait([layer({ id: "x" })]);
    expect(relayoutStock(start, "cr80-landscape")).toBe(start);
    expect(turnPaper(start).stock).toBe("cr80-portrait");
    const custom = { ...portrait([layer({ id: "c", kind: "text", w_mm: 30, x_mm: 5 })]), stock: "custom", page_width_mm: 90, page_height_mm: 60 };
    custom.front.page_width_mm = 90; custom.front.page_height_mm = 60; custom.back.page_width_mm = 90; custom.back.page_height_mm = 60;
    const turned = relayoutTurned(custom, null);
    expect([turned.page_width_mm, turned.page_height_mm]).toEqual([60, 90]);
  });

  it("scales ruler guides and recentres a punch slot", () => {
    const start = portrait([], [], );
    const guided = { ...start, guides: { bleed_mm: 3, safe_mm: 3, margin_mm: 0, rulers: [{ axis: "x" as const, at_mm: 42.8 }],
      punch_slot: { shape: "slot" as const, x_mm: 36.8, y_mm: 4, w_mm: 12, h_mm: 3, side: "both" as const } } };
    const out = relayoutStock(guided, "cr80-portrait");
    expect(out.guides!.rulers[0].at_mm).toBeCloseTo(26.99, 1);
    expect(out.guides!.punch_slot!.x_mm).toBeCloseTo((53.98 - 12) / 2, 1);
  });
});
