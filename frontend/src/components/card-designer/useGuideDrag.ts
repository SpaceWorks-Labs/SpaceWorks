// Draggable guide lines. A press on a ruler that moves drags out a new guide; a press on an existing guide moves it; dropping a
// guide outside the card (back on a ruler) deletes it. The same guides can be moved with the arrow keys and removed with Delete
// (GuideStrips in GuidesOverlay) and edited as numbers in the Page panel. Guides live in `guides.rulers` (editor-only, at most 20).
import { useCallback, useRef, useState, type PointerEvent as ReactPointerEvent, type RefObject } from "react";

import { useGuideLockRef } from "./guideLock";

export type Ruler = { axis: "x" | "y"; at_mm: number };
export const MAX_GUIDES = 20;
const half = (mm: number) => Math.round(mm * 2) / 2;

/** The rulers after dropping guide `index` (or a new one when null) at `atMm`, or `null` removes it. Never a duplicate, never > 20. */
export function dropGuide(rulers: Ruler[], axis: "x" | "y", index: number | null, atMm: number | null): Ruler[] {
  const rest = index === null ? rulers : rulers.filter((_ruler, i) => i !== index);
  if (atMm === null) return rest;
  if (rest.some((ruler) => ruler.axis === axis && ruler.at_mm === atMm)) return rest;
  if (index === null && rest.length >= MAX_GUIDES) return rest;
  return index === null ? [...rest, { axis, at_mm: atMm }]
    : [...rulers.slice(0, index), { axis, at_mm: atMm }, ...rulers.slice(index + 1)].filter((ruler, i, all) =>
      all.findIndex((other) => other.axis === ruler.axis && other.at_mm === ruler.at_mm) === i);
}

export type GuidePreview = { axis: "x" | "y"; at: number; inside: boolean; index: number | null };

export function useGuideDrag({ surface, px, widthMm, heightMm, rulers, onChange }: {
  surface: RefObject<HTMLDivElement | null>; px: number; widthMm: number; heightMm: number; rulers: Ruler[];
  onChange?: (rulers: Ruler[]) => void;
}) {
  const [preview, setPreview] = useState<GuidePreview | null>(null);
  const dragged = useRef(false);
  const latest = useRef({ rulers, onChange, px, widthMm, heightMm });
  latest.current = { rulers, onChange, px, widthMm, heightMm };
  const locked = useGuideLockRef();

  const begin = useCallback((axis: "x" | "y", index: number | null, event: { clientX: number; clientY: number; pointerId?: number }) => {
    const node = surface.current;
    if (!node || !latest.current.onChange || locked.current) return false;
    dragged.current = false;
    const origin = { x: event.clientX, y: event.clientY };
    const at = (clientX: number, clientY: number) => {
      const rect = node.getBoundingClientRect();
      const { px: scale, widthMm: w, heightMm: h } = latest.current;
      const mm = axis === "x" ? (clientX - rect.left) / scale : (clientY - rect.top) / scale;
      const limit = axis === "x" ? w : h;
      const cross = axis === "x" ? (clientY - rect.top) / scale : (clientX - rect.left) / scale;
      const crossLimit = axis === "x" ? h : w;
      return { mm: half(mm), inside: mm >= 0 && mm <= limit && cross >= 0 && cross <= crossLimit };
    };
    const move = (next: PointerEvent) => {
      if (!dragged.current && Math.hypot(next.clientX - origin.x, next.clientY - origin.y) < 3) return;
      dragged.current = true;
      const place = at(next.clientX, next.clientY);
      setPreview({ axis, at: place.mm, inside: place.inside, index });
    };
    const end = (next: PointerEvent) => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end);
      setPreview(null);
      if (!dragged.current || next.type === "pointercancel") return;
      const place = at(next.clientX, next.clientY);
      const { rulers: current, onChange: commit } = latest.current;
      if (index === null && !place.inside) return;
      commit?.(dropGuide(current, axis, index, place.inside ? place.mm : null));
      // The click that follows a drag that ended on the ruler must not add a second guide.
      window.setTimeout(() => { dragged.current = false; }, 0);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
    return true;
  }, [surface, locked]);

  const startNew = useCallback((axis: "x" | "y", event: ReactPointerEvent) => { begin(axis, null, event); }, [begin]);
  const startMove = useCallback((index: number, event: ReactPointerEvent) => {
    event.stopPropagation();
    const ruler = latest.current.rulers[index];
    if (ruler) begin(ruler.axis, index, event);
  }, [begin]);
  const nudge = useCallback((index: number, deltaMm: number) => {
    const { rulers: current, onChange: commit } = latest.current;
    const ruler = current[index];
    if (!ruler || !commit || locked.current) return;
    const limit = ruler.axis === "x" ? latest.current.widthMm : latest.current.heightMm;
    commit(dropGuide(current, ruler.axis, index, Math.min(limit, Math.max(0, half(ruler.at_mm + deltaMm)))));
  }, [locked]);
  const remove = useCallback((index: number) => {
    const { rulers: current, onChange: commit } = latest.current;
    if (commit && !locked.current) commit(dropGuide(current, current[index]?.axis ?? "x", index, null));
  }, [locked]);
  /** True when the click that just ended was the end of a guide drag (so the ruler's own click handler must not add one). */
  const wasDrag = useCallback(() => dragged.current, []);

  return { preview, startNew, startMove, nudge, remove, wasDrag };
}
