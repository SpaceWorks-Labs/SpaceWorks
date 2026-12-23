// Preflight: what to fix before printing, checked as you edit. Errors are what the server
// refuses on publish (contrast, QR and barcode sizes); warnings are what tends to print badly.
import { isQrKind } from "./qrKinds";
import { ph, plural, t } from "@lingui/core/macro";
import type { CardDocument, CardDomain, Layer, Side, SideName } from "./cardTypes";
import { qrMinimum, SAFE_AREA_MM } from "./cardGeometry";
import { layerContrast, MINIMUM_RATIO } from "./contrast";
import { barcodeMinimum, symbologyOf } from "./barcodes";
import { layerName } from "./designDocument";

export type Severity = "error" | "warn" | "info";
export type Issue = { id: string; severity: Severity; side: SideName; layerId: string | null; message: string };

const TEXT = new Set(["text", "data_field"]);
const isQr = (layer: Layer) => isQrKind(layer.kind);
const visible = (side: Side) => side.layers.filter((layer) => !layer.hidden);
const quote = (layer: Layer) => `“${layerName(layer)}”`;
const SCAN_SIZE_TOLERANCE_MM = 0.01;
const EDGE_TOLERANCE_MM = 0.05;

function overlaps(a: Layer, b: Layer) {
  const w = Math.min(a.x_mm + a.w_mm, b.x_mm + b.w_mm) - Math.max(a.x_mm, b.x_mm);
  const h = Math.min(a.y_mm + a.h_mm, b.y_mm + b.h_mm) - Math.max(a.y_mm, b.y_mm);
  return w > 0.3 && h > 0.3;
}

function hasName(layer: Layer) {
  return TEXT.has(layer.kind) && (layer.field === "name" || /{{\s*name\s*}}/.test(layer.text ?? ""));
}

function outsideInset(side: Side, layer: Layer, inset: number, rotated = false) {
  const theta = rotated ? (layer.rotation ?? 0) * Math.PI / 180 : 0;
  const w = Math.abs(Math.cos(theta)) * layer.w_mm + Math.abs(Math.sin(theta)) * layer.h_mm;
  const h = Math.abs(Math.sin(theta)) * layer.w_mm + Math.abs(Math.cos(theta)) * layer.h_mm;
  const x = layer.x_mm + (layer.w_mm - w) / 2;
  const y = layer.y_mm + (layer.h_mm - h) / 2;
  return x < inset - EDGE_TOLERANCE_MM || y < inset - EDGE_TOLERANCE_MM
    || x + w > side.page_width_mm - inset + EDGE_TOLERANCE_MM
    || y + h > side.page_height_mm - inset + EDGE_TOLERANCE_MM;
}

function checkSide(side: Side, name: SideName, stock: string, safeMm: number, assetColours: Record<string, string>): Issue[] {
  const issues: Issue[] = [];
  const add = (rule: string, severity: Severity, layer: Layer | null, message: string) =>
    issues.push({ id: `${rule}:${name}:${layer?.id ?? "side"}`, severity, side: name, layerId: layer?.id ?? null, message });
  const shown = visible(side);
  const texts: Layer[] = [];
  side.layers.forEach((layer, index) => {
    const qr = isQr(layer);
    const barcode = layer.kind === "barcode";
    const scan = qr || barcode;
    const text = TEXT.has(layer.kind);
    if (!layer.hidden && (text || scan) && outsideInset(side, layer, safeMm, scan)) {
      add("safe", "warn", layer, t`${ph({ quote: quote(layer) })} is outside the ${safeMm} mm safe area, so the edge of the card may cut it.`);
    }
    if (!layer.hidden && text) {
      const contrast = layerContrast(side, index, assetColours);
      if (contrast !== null && contrast < MINIMUM_RATIO) {
        add("contrast", "error", layer, t`${ph({ quote: quote(layer) })} is hard to read (${ph({ contrast: contrast.toFixed(1) })}:1). Publishing needs ${MINIMUM_RATIO}:1.`);
      }
      const under = texts.find((other) => overlaps(other, layer));
      if (under) add("overlap", "warn", layer, t`${ph({ quote: quote(layer) })} overlaps ${ph({ under: quote(under) })}.`);
      texts.push(layer);
    }
    if (scan) {
      const type = qr ? "qr" : "barcode";
      const label = quote(layer);
      if (outsideInset(side, layer, 0, true)) {
        add(`${type}-edge`, "error", layer, t`${label} extends beyond the card edge.`);
      }
      if ((layer.opacity ?? 100) !== 100) {
        add(`${type}-opacity`, "error", layer, t`${label} needs full opacity for scanners to read it.`);
      }
      if ((layer.rotation ?? 0) % 90 !== 0) {
        add(`${type}-angle`, "error", layer, t`${ph({ quote: quote(layer) })} must be square-on: turn it by right angles only.`);
      }
    }
    if (qr) {
      const minimum = qrMinimum(stock);
      if (Math.min(layer.w_mm, layer.h_mm) < minimum - SCAN_SIZE_TOLERANCE_MM) {
        add("qr-size", "error", layer, t`${ph({ quote: quote(layer) })} is smaller than ${minimum} mm, so some phones cannot read it.`);
      }
    }
    if (barcode) {
      const { w: minimum, h: minHeight } = barcodeMinimum(symbologyOf(layer), layer.source);
      if (minimum > side.page_width_mm - 2 * SAFE_AREA_MM) {
        add("barcode-card", "error", layer, t`This card is too narrow for ${ph({ quote: quote(layer) })}: it needs ${minimum} mm. Use a landscape or larger card.`);
      }
      if (layer.w_mm < minimum - SCAN_SIZE_TOLERANCE_MM || layer.h_mm < minHeight - SCAN_SIZE_TOLERANCE_MM) {
        add("barcode-size", "error", layer, t`${ph({ quote: quote(layer) })} needs at least ${minimum} × ${minHeight} mm for a scanner to read it.`);
      }
    }
  });
  const hidden = side.layers.length - shown.length;
  if (hidden) {
    add("hidden", "info", null, name === "front"
      ? plural(hidden, { one: "# hidden layer on the front will not print.", other: "# hidden layers on the front will not print." })
      : plural(hidden, { one: "# hidden layer on the back will not print.", other: "# hidden layers on the back will not print." }));
  }
  return issues;
}

export function preflight(document: CardDocument, domain: CardDomain, assetColours: Record<string, string> = {}): Issue[] {
  const safeMm = document.guides?.safe_mm ?? SAFE_AREA_MM;
  const issues = checkSide(document.front, "front", document.stock, safeMm, assetColours);
  if (document.back_enabled) {
    issues.push(...checkSide(document.back, "back", document.stock, safeMm, assetColours));
    if (!visible(document.back).length) {
      issues.push({ id: "back-empty", severity: "warn", side: "back", layerId: null,
        message: t`The back is switched on but has nothing on it. Add layers or switch two-sided off.` });
    }
  }
  if (!visible(document.front).some(hasName)) {
    issues.push({ id: "no-name", severity: "warn", side: "front", layerId: null,
      message: t`The front has no name on it. Add a Name data field or ${ph({ nameToken: "{{name}}" })} in a text layer.` });
  }
  if (domain === "member_cards") {
    const all = [...visible(document.front), ...(document.back_enabled ? visible(document.back) : [])];
    if (!all.some((layer) => isQr(layer) || layer.kind === "barcode")) {
      issues.push({ id: "no-code", severity: "warn", side: "front", layerId: null,
        message: t`Nothing on this card can be scanned. Add a desk QR or barcode for the desk, or a check QR.` });
    }
  }
  const order: Record<Severity, number> = { error: 0, warn: 1, info: 2 };
  return issues.sort((a, b) => order[a.severity] - order[b.severity]);
}

/** The number on the toolbar badge: errors and warnings (notes do not count). */
export function issueCount(issues: Issue[]) {
  return issues.filter((issue) => issue.severity !== "info").length;
}
