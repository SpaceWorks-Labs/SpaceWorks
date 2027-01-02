// Load every font family/weight the given documents use (the designer, the template gallery).
import { useEffect, useMemo } from "react";

import type { CardDocument } from "./cardTypes";
import { loadCardFallback, loadPreviewFont, previewFontResource } from "./fontLoader";
import { mergeSealText, sealLabelStyle, signatoryName, signatoryTitle, SIGNATURE_FRACTIONS } from "./layerViewsCertificate";
import { resolveSpans } from "./studioText";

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

export function previewFontSamples(documents: CardDocument[], values: Record<string, string>) {
  return documents.flatMap((document) => {
    const samples: { text: string; family: string; weight: number }[] = [];
    if (document.watermark?.kind === "text") samples.push({ text: document.watermark.text, family: "Outfit", weight: 700 });
    const layers = document.back_enabled ? [...document.front.layers, ...document.back.layers] : document.front.layers;
    for (const layer of layers) {
      if (layer.hidden) continue;
      const family = layer.font_family ?? "Outfit";
      const weight = layer.font_weight ?? 400;
      if (layer.kind === "text" || layer.kind === "data_field") {
        samples.push(...resolveSpans(layer, values, values.locale));
      } else if (layer.kind === "certificate_id") {
        const text = layer.format === "short" ? (values.serial_short ?? values.serial?.slice(0, 8) ?? "").toUpperCase() : values.serial ?? "";
        samples.push({ family, weight, text });
      } else if (layer.kind === "seal") {
        const spec = sealLabelStyle(layer);
        for (const text of [layer.label, layer.ring_text]) {
          if (text) samples.push({ family: spec.font_family, weight: spec.font_weight, text: mergeSealText(text, values) });
        }
      } else if (layer.kind === "signature" || layer.kind === "signature_row") {
        const slots = layer.kind === "signature" ? [layer.signatory_slot ?? 1] : layer.slots ?? [1, 2];
        for (const slot of slots) {
          const name = signatoryName(values, slot);
          if (!name) continue;
          if (layer.show_name !== false) samples.push({ family, weight: layer.font_weight ?? 600, text: name });
          if (layer.show_title !== false) samples.push({ family, weight: SIGNATURE_FRACTIONS.title_weight, text: signatoryTitle(values, slot) });
        }
      }
    }
    return samples.filter(({ text }) => text.trim());
  });
}

const EMPTY_VALUES: Record<string, string> = {};

export function useCardFonts(designId: number, documents: CardDocument[], values = EMPTY_VALUES, certificateEventId?: number) {
  const keys = useMemo(() => fontKeys(documents).join(","), [documents]);
  const samples = useMemo(() => previewFontSamples(documents, values), [documents, values]);
  useEffect(() => {
    const resource = previewFontResource(designId, certificateEventId);
    const styled = new Set(keys ? keys.split(",") : []);
    for (const { text, family, weight } of samples) {
      styled.add(`${family}|${weight}`);
      void loadCardFallback(text, family, weight, resource);
    }
    for (const key of styled) {
      const [family, weight] = key.split("|");
      void loadPreviewFont(family, Number(weight), resource);
    }
  }, [designId, keys, samples, certificateEventId]);
}
