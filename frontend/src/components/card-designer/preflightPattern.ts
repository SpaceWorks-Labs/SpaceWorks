// The per-side pattern budget (twin of `layout_canva.side_pattern_budget`): all patterns on one side together may draw at most
// 12000 primitives, because the server refuses a larger side at save and a print PDF with bleed draws a side nine times.
// Registered through `laneBrand.preflightChecks`, so the Checks panel explains it before a save is refused.
import { ph, t } from "@lingui/core/macro";

import type { CardDocument, Side, SideName } from "./cardTypes";
import { patternPrimitives } from "./patternSpec";
import type { Issue } from "./preflight";

export const MAX_SIDE_PATTERN_PRIMITIVES = 12000;

export function sidePatternPrimitives(side: Side): number {
  let total = side.pattern ? patternPrimitives(side.pattern, side.page_width_mm, side.page_height_mm).length : 0;
  for (const layer of side.layers) if (layer.pattern) total += patternPrimitives(layer.pattern, layer.w_mm, layer.h_mm).length;
  return total;
}

export function patternBudgetCheck(document: CardDocument): Issue[] {
  const issues: Issue[] = [];
  (["front", "back"] as SideName[]).forEach((name) => {
    if (name === "back" && !document.back_enabled) return;
    if (sidePatternPrimitives(document[name]) <= MAX_SIDE_PATTERN_PRIMITIVES) return;
    issues.push({ id: `pattern-budget:${name}`, severity: "error", side: name, layerId: null,
      message: t`Too many patterns on the ${ph({ name: name === "front" ? t`front` : t`back` })}. Remove a pattern or make its tiles larger, or it cannot be saved.` });
  });
  return issues;
}
