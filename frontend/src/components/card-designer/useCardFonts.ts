// Load every font family/weight the given documents use (the designer, the template gallery).
import { useEffect, useMemo } from "react";

import type { CardDocument } from "./cardTypes";
import { loadCardFont } from "./fontLoader";
import { sealLabelStyle, SIGNATURE_FRACTIONS } from "./layerViewsCertificate";

export function fontKeys(documents: CardDocument[]) {
  const keys = documents.flatMap((document) => [...document.front.layers, ...document.back.layers]).flatMap((layer) => {
    if (layer.kind === "seal") {
      const style = sealLabelStyle(layer);
      return [`${style.font_family}|${style.font_weight}`];
    }
    if (!layer.font_family) return [];
    const primary = `${layer.font_family}|${layer.font_weight ?? 400}`;
    return layer.kind === "signature" || layer.kind === "signature_row"
      ? [primary, `${layer.font_family}|${SIGNATURE_FRACTIONS.title_weight}`] : [primary];
  });
  return [...new Set(keys)].sort();
}

export function useCardFonts(designId: number, documents: CardDocument[]) {
  const keys = useMemo(() => fontKeys(documents).join(","), [documents]);
  useEffect(() => {
    if (!keys) return;
    keys.split(",").forEach((key) => { const [family, weight] = key.split("|"); void loadCardFont(designId, family, Number(weight)); });
  }, [designId, keys]);
}
