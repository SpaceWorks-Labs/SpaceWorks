// Text case (lane L3): the TS twin matches the server's golden strings (fixtures/text_case.json) and the named edge cases.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { applyCase, effectiveCase, spanCase } from "./textCase";
import { resolveSpans } from "./studioText";
import { newLayer } from "./designDocument";

const fixture = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/text_case.json"), "utf-8")) as
  { cases: { text: string; mode: "upper" | "lower" | "title"; expected: string }[] };

describe("text case", () => {
  it("matches every golden string the server produces", () => {
    expect(fixture.cases.length).toBeGreaterThan(30);
    for (const item of fixture.cases) expect(applyCase(item.text, item.mode), `${item.mode}: ${item.text}`).toBe(item.expected);
  });
  it.each([
    ["o'brien", "O'Brien"], ["O'BRIEN", "O'Brien"], ["anne-marie smith", "Anne-Marie Smith"], ["don't STOP", "Don't Stop"],
    ["d’angelo", "D’Angelo"], ["émilie DUPONT-ÉTIENNE", "Émilie Dupont-Étienne"], ["3rd floor", "3rd Floor"],
    ["", ""], ["mary  jane", "Mary  Jane"], ["rock'n'roll", "Rock'n'roll"],
  ])("title-cases %j as %j", (source, expected) => { expect(applyCase(source, "title")).toBe(expected); });
  it("upper-cases accented capitals and the sharp s, and lower-cases back", () => {
    expect(applyCase("straße école", "upper")).toBe("STRASSE ÉCOLE");
    expect(applyCase("ÉCOLE", "lower")).toBe("école");
  });
  it("treats the Turkish dotted capital I the same way the server does (no locale rules)", () => {
    const turkish = "İstanbul";
    expect(applyCase(turkish, "lower")).toBe(turkish.toLowerCase());
    expect(applyCase(turkish, "title")).toBe(fixture.cases.find((item) => item.text === "İstanbul İzmir" && item.mode === "title")!.expected.split(" ")[0]);
  });
  it("leaves text as typed when there is no mode", () => {
    expect(applyCase("As Typed", undefined)).toBe("As Typed");
    expect(applyCase("As Typed", null)).toBe("As Typed");
  });
  it("lets text_case win over the legacy uppercase flag", () => {
    expect(effectiveCase({ text_case: "lower", uppercase: true })).toBe("lower");
    expect(effectiveCase({ uppercase: true })).toBe("upper");
    expect(effectiveCase({})).toBeUndefined();
  });
  it("resolves a span's case from itself, then the layer", () => {
    expect(spanCase({ text_case: "lower" }, { text_case: "upper" })).toBe("lower");
    expect(spanCase({ uppercase: false }, { uppercase: true })).toBeUndefined();
    expect(spanCase({}, { text_case: "title", uppercase: true })).toBe("title");
  });
  it("cases rich-text spans after tag substitution", () => {
    const side = { page_width_mm: 54, page_height_mm: 86, background: { kind: "colour", colour: "#FFFFFF" } as const, layers: [] };
    const layer = newLayer("text", side, "cr80-portrait", { text_case: "title", spans: [{ text: "{{name}} ", text_case: "upper" }, { text: "woRKs" }] });
    expect(resolveSpans(layer, { name: "fathima" }).map((span) => span.text)).toEqual(["FATHIMA ", "Works"]);
  });
});
