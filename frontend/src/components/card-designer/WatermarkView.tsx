// The design's watermark on screen, drawn under every layer exactly as the renderer does
// (apps/card_designs/rendering_background.draw_watermark): text in Outfit at 700 (the bundled Outfit Bold), centred and
// turned by its angle, sized from the card; an image contained in the middle 70 %.
import type { Watermark } from "./cardTypes";
import { useAssetUrl } from "./CardLayerView";
import { cardFontStack } from "./fontLoader";

function monoColour(hex: string) {
  const [r, g, b] = [1, 3, 5].map((offset) => {
    const c = parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.4 ? "#000000" : "#FFFFFF";
}

export function WatermarkView({ watermark, widthMm, heightMm, px, mono, designId, imageUrl }: {
  watermark: Watermark | undefined; widthMm: number; heightMm: number; px: number; mono: boolean; designId: number;
  /** A ready URL (the holder's own card); otherwise the designer fetches the asset itself. */
  imageUrl?: string | null;
}) {
  const fetched = useAssetUrl(designId, imageUrl === undefined && watermark?.kind === "image" ? watermark.asset_id : null);
  if (!watermark || watermark.kind === "none") return null;
  const opacity = watermark.opacity_pct / 100;
  if (watermark.kind === "image") {
    const url = imageUrl ?? fetched;
    return url ? <img src={url} alt="" aria-hidden="true" className="pointer-events-none absolute object-contain"
      style={{ left: "15%", top: "15%", width: "70%", height: "70%", opacity, filter: mono ? "grayscale(1)" : undefined }} />
      : null;
  }
  if (!watermark.text.trim()) return null;
  const sizeMm = Math.min((widthMm / Math.max(4, [...watermark.text].length)) * 1.6, heightMm * 0.4);
  return <svg aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden"
    width={widthMm * px} height={heightMm * px} viewBox={`0 0 ${widthMm} ${heightMm}`}>
    <g transform={`translate(${widthMm / 2} ${heightMm / 2}) rotate(${watermark.angle_deg})`}>
      <text x={0} y={sizeMm / 3} textAnchor="middle" fontFamily={cardFontStack("Outfit", 700)} fontWeight={700}
        fontSize={sizeMm} opacity={opacity} fill={mono ? monoColour(watermark.colour) : watermark.colour}
        style={{ whiteSpace: "pre" }}>{watermark.text}</text>
    </g>
  </svg>;
}
