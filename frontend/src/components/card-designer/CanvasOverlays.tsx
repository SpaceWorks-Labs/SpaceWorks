// What the canvas draws over the card while you work: snap guides, equal-spacing hints, the
// box around a multi-selection and the live position/size readout. Decorative (aria-hidden):
// the same numbers are in the inspector for screen readers.
import type { Guide, SpacingHint } from "./canvasMath";
import type { Gap } from "./distances";
import type { Box } from "./selection";

export type Readout = { box: Box; text: string };
const GUIDE = "#FF7447";
const MEASURE = GUIDE; // the same orange as the snap guides: no new colour

/** One distance indicator: a bracketed line with the gap in millimetres (the same numbers are in the inspector). */
function GapMark({ gap, px }: { gap: Gap; px: number }) {
  const along = gap.axis === "x";
  const style = along
    ? { left: gap.from * px, width: (gap.to - gap.from) * px, top: gap.cross * px, height: 0, borderTop: `1px solid ${MEASURE}`,
      borderLeft: `1px solid ${MEASURE}`, borderRight: `1px solid ${MEASURE}` }
    : { top: gap.from * px, height: (gap.to - gap.from) * px, left: gap.cross * px, width: 0, borderLeft: `1px solid ${MEASURE}`,
      borderTop: `1px solid ${MEASURE}`, borderBottom: `1px solid ${MEASURE}` };
  const mid = (gap.from + gap.to) / 2;
  return <>
    <span aria-hidden="true" data-gap="" className="pointer-events-none absolute" style={style} />
    <span aria-hidden="true" className="pointer-events-none absolute z-10 rounded-sm bg-ink px-1 text-[10px] font-semibold leading-4 tabular-nums text-panel"
      style={along ? { left: mid * px, top: gap.cross * px - 16, transform: "translateX(-50%)" }
        : { top: mid * px, left: gap.cross * px + 4, transform: "translateY(-50%)" }}>{gap.mm.toFixed(1)}</span>
  </>;
}

export function CanvasOverlays({ px, guides, hints, bounds, readout, gaps = [] }: {
  px: number; guides: Guide[]; hints: SpacingHint[]; bounds: Box | null; readout: Readout | null; gaps?: Gap[];
}) {
  return <>
    {gaps.map((gap, index) => <GapMark key={`d${index}`} gap={gap} px={px} />)}
    {bounds ? <span aria-hidden="true" className="pointer-events-none absolute border border-dashed border-accent-ink"
      style={{ left: bounds.x * px - 2, top: bounds.y * px - 2, width: bounds.w * px + 4, height: bounds.h * px + 4 }} /> : null}
    {guides.map((guide, index) => <span key={`g${index}`} aria-hidden="true" className="pointer-events-none absolute"
      style={{ background: GUIDE, ...(guide.axis === "x" ? { left: guide.at * px, top: 0, bottom: 0, width: 1 }
        : { top: guide.at * px, left: 0, right: 0, height: 1 }) }} />)}
    {hints.flatMap((hint, index) => hint.gaps.map(([from, to], gap) => <span key={`h${index}-${gap}`} aria-hidden="true"
      className="pointer-events-none absolute" style={hint.axis === "x"
        ? { left: from * px, width: (to - from) * px, top: hint.cross * px, height: 0, borderTop: `1px solid ${GUIDE}`,
          borderLeft: `1px solid ${GUIDE}`, borderRight: `1px solid ${GUIDE}` }
        : { top: from * px, height: (to - from) * px, left: hint.cross * px, width: 0, borderLeft: `1px solid ${GUIDE}`,
          borderTop: `1px solid ${GUIDE}`, borderBottom: `1px solid ${GUIDE}` }} />))}
    {readout ? <span aria-hidden="true"
      className="pointer-events-none absolute z-10 whitespace-nowrap rounded-control bg-ink px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-panel shadow-overlay"
      style={{ left: Math.max(2, readout.box.x * px),
        top: readout.box.y * px > 26 ? readout.box.y * px - 24 : (readout.box.y + readout.box.h) * px + 4 }}>
      {readout.text}</span> : null}
  </>;
}

export const mm = (value: number) => value.toFixed(1);
