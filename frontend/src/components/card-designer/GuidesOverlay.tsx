// Editor-only guides drawn over a side: the safe zone, the printer margin, the punch slot
// and custom rulers (the bleed band sits outside the trim, in CanvasFrame). Never printed. The drawing is decorative
// (aria-hidden); each ruler line also has a focusable strip (arrows move it, Delete removes it, drag moves it) and the same
// numbers live in the Guides panel.
import { ph, t } from "@lingui/core/macro";
import type { PointerEvent as ReactPointerEvent } from "react";

import type { Guides, SideName } from "./cardTypes";
import { SAFE_AREA_MM } from "./cardGeometry";
import type { GuidePreview } from "./useGuideDrag";

export const DEFAULT_GUIDES: Guides = { bleed_mm: 0, safe_mm: SAFE_AREA_MM, margin_mm: 0, punch_slot: null, rulers: [] };
export const guidesOf = (guides?: Guides): Guides => ({ ...DEFAULT_GUIDES, ...guides });
const COLOUR = "#7C3AED";

export type GuideHandlers = {
  onStartMove: (index: number, event: ReactPointerEvent) => void; onNudge: (index: number, deltaMm: number) => void;
  onRemove: (index: number) => void; preview: GuidePreview | null; locked: boolean;
};

function GuideStrips({ rulers, px, handlers, width, height }: { rulers: Guides["rulers"]; px: number; handlers: GuideHandlers; width?: number; height?: number }) {
  return <>
    {rulers.map((ruler, index) => {
      const vertical = ruler.axis === "x";
      const label = vertical ? t`Vertical guide at ${ph({ atMm: ruler.at_mm })} mm` : t`Horizontal guide at ${ph({ atMm: ruler.at_mm })} mm`;
      const keys = vertical ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
      return <div key={index} role="separator" tabIndex={handlers.locked ? -1 : 0} aria-orientation={vertical ? "vertical" : "horizontal"}
        aria-valuemin={0} aria-valuemax={(vertical ? width : height) ?? Math.max(100, ruler.at_mm)} aria-valuenow={ruler.at_mm} aria-valuetext={t`${ph({ atMm: ruler.at_mm })} mm`} aria-label={handlers.locked ? t`${label}, locked` : label}
        className={`absolute focus-visible:outline-2 focus-visible:outline-focus ${handlers.locked ? "" : "pointer-events-auto"} ${vertical ? "cursor-col-resize" : "cursor-row-resize"}`}
        style={vertical ? { left: ruler.at_mm * px - 3, top: 0, bottom: 0, width: 7 } : { top: ruler.at_mm * px - 3, left: 0, right: 0, height: 7 }}
        onPointerDown={(event) => handlers.onStartMove(index, event)}
        onKeyDown={(event) => {
          if (handlers.locked) return;
          const step = event.shiftKey ? 5 : 0.5;
          if (event.key === keys[0]) handlers.onNudge(index, -step);
          else if (event.key === keys[1]) handlers.onNudge(index, step);
          else if (event.key === "Delete" || event.key === "Backspace") handlers.onRemove(index);
          else return;
          event.preventDefault();
          event.stopPropagation();
        }} />;
    })}
  </>;
}

export function GuidesOverlay({ guides, px, side, handlers, width, height }: {
  guides?: Guides; px: number; side: SideName; width?: number; height?: number; /** Present on the editable canvas: ruler lines get drag and keyboard handles. */ handlers?: GuideHandlers;
}) {
  const g = guidesOf(guides);
  const slot = g.punch_slot && (g.punch_slot.side === "both" || g.punch_slot.side === side) ? g.punch_slot : null;
  const preview = handlers?.preview;
  return <div className="pointer-events-none absolute inset-0">
    <div aria-hidden="true" className="pointer-events-none absolute inset-0">
      {g.safe_mm > 0 ? <div className="absolute border border-dashed border-accent-ink/50" style={{ inset: g.safe_mm * px }} /> : null}
      {g.margin_mm > 0 ? <div className="absolute border border-dashed" style={{ inset: g.margin_mm * px, borderColor: "#B45309" }} /> : null}
      {g.rulers.map((ruler, index) => <span key={index} className="absolute"
        style={{ background: COLOUR, opacity: preview?.index === index ? 0.3 : 1, ...(ruler.axis === "x" ? { left: ruler.at_mm * px, top: 0, bottom: 0, width: 1 }
          : { top: ruler.at_mm * px, left: 0, right: 0, height: 1 }) }} />)}
      {preview ? <span className="absolute" style={{ background: preview.inside ? COLOUR : "#BE123C", ...(preview.axis === "x"
        ? { left: preview.at * px, top: 0, bottom: 0, width: 1 } : { top: preview.at * px, left: 0, right: 0, height: 1 }) }} /> : null}
      {slot ? <div className="absolute border-2 border-dashed" style={{ left: slot.x_mm * px, top: slot.y_mm * px,
        width: slot.w_mm * px, height: slot.h_mm * px, borderColor: "#BE123C", background: "rgba(190,18,60,0.08)",
        borderRadius: slot.shape === "round" ? "50%" : slot.h_mm * px / 2 }} /> : null}
    </div>
    {handlers ? <GuideStrips rulers={g.rulers} px={px} handlers={handlers} width={width} height={height} /> : null}
  </div>;
}

/** A punch slot centred horizontally near the top: a 12 x 3 mm pill or a 5 mm circle (spec section 1). */
export function newPunchSlot(shape: "slot" | "round", widthMm: number, side: "front" | "back" | "both" = "both") {
  const w = shape === "slot" ? 12 : 5, h = shape === "slot" ? 3 : 5;
  return { shape, x_mm: Math.round((widthMm - w) * 5) / 10, y_mm: 4, w_mm: w, h_mm: h, side };
}
