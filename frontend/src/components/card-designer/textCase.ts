// Text case (`text_case`: upper | lower | title): the TypeScript twin of apps/card_designs/text_case.py, held to the same
// golden strings (fixtures/text_case.json). Applied AFTER data-tag substitution and translation and BEFORE fitting and wrapping.
// Title case capitalises each word and lowers the rest; a word starts after whitespace, a hyphen, a dash, a slash or a bracket,
// and after an apostrophe only when ONE letter precedes it (O'Brien, D'Angelo, but "don't" stays "Don't").
import type { Layer, Span, TextCase } from "./cardTypes";

const APOSTROPHES = new Set(["'", "’", "ʼ"]);

function title(text: string): string {
  let out = "", start = true, run = 0;
  for (const char of text) {
    if (/\p{L}/u.test(char)) {
      out += start ? char.toUpperCase() : char.toLowerCase();
      start = false; run += 1;
    } else if (/\p{M}/u.test(char)) {
      out += char; start = false;
    } else if (/\p{N}/u.test(char)) {
      out += char; start = false; run += 1;
    } else if (APOSTROPHES.has(char)) {
      out += char;
      start = run === 1;  // O'Brien, D'Angelo; not don't or rock'n'roll
      if (start) run = 0;
    } else {
      out += char; start = true; run = 0;
    }
  }
  return out;
}

/** `text` re-cased for `mode` (undefined / null: as typed). */
export function applyCase(text: string, mode: TextCase | null | undefined): string {
  if (mode === "upper") return text.toUpperCase();
  if (mode === "lower") return text.toLowerCase();
  if (mode === "title") return title(text);
  return text;
}

/** The case a layer is set in: `text_case` wins over the legacy `uppercase` flag. */
export const effectiveCase = (layer: Pick<Layer, "text_case" | "uppercase">): TextCase | undefined =>
  layer.text_case ?? (layer.uppercase ? "upper" : undefined);

/** The case a rich-text span is set in: its own `text_case`, else its own `uppercase` (false = as typed), else the layer's. */
export function spanCase(span: Pick<Span, "text_case" | "uppercase">, layer: Pick<Layer, "text_case" | "uppercase">): TextCase | undefined {
  if (span.text_case) return span.text_case;
  if (span.uppercase !== undefined && span.uppercase !== null) return span.uppercase ? "upper" : undefined;
  return effectiveCase(layer);
}
