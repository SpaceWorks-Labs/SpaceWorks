// The alt-text preflight check (CARD-STUDIO-CANVA I10): a non-blocking warning for every visible picture or logo layer that
// has no alt text. Registered through `laneBrand.preflightChecks`, so it joins the Checks panel; `preflight.ts` is unchanged.
import { ph, t } from "@lingui/core/macro";

import type { CardDocument, Layer, SideName } from "./cardTypes";
import { layerName } from "./designDocument";
import type { Issue } from "./preflight";

const NEEDS_ALT = new Set(["image", "logo"]);

export function altTextCheck(document: CardDocument): Issue[] {
  const issues: Issue[] = [];
  (["front", "back"] as SideName[]).forEach((name) => {
    if (name === "back" && !document.back_enabled) return;
    document[name].layers.forEach((layer: Layer) => {
      if (layer.hidden || !NEEDS_ALT.has(layer.kind) || (layer.alt ?? "").trim()) return;
      issues.push({ id: `alt:${name}:${layer.id}`, severity: "warn", side: name, layerId: layer.id,
        message: t`“${ph({ layerName: layerName(layer) })}” has no alt text, so a screen reader cannot describe it.` });
    });
  });
  return issues;
}
