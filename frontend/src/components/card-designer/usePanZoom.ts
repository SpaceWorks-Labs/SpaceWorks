// Panning (Space + drag, middle button, the Hand tool) and zoom toward the cursor for the canvas viewport. The pure maths is
// in panning.ts; this hook only wires it to the DOM so CardCanvas stays small.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type RefObject } from "react";

import { isTypingTarget } from "./shortcuts";
import { isPanPress, panScroll, scrollForAnchor, zoomAnchor, type ZoomAnchor } from "./panning";

const SPACE_BLOCKERS = "button, a, summary";

export function usePanZoom({ viewport, surface, px, handTool }: {
  viewport: RefObject<HTMLDivElement | null>; surface: RefObject<HTMLDivElement | null>; px: number; handTool: boolean;
}) {
  const [spaceHeld, setSpaceHeld] = useState(false);
  const space = useRef(false);
  const anchor = useRef<ZoomAnchor | null>(null);

  useEffect(() => {
    const inCanvas = (target: EventTarget | null) => Boolean((target as HTMLElement | null)?.closest?.("[data-card-viewport]"));
    function down(event: KeyboardEvent) {
      if (event.code !== "Space" || event.repeat || isTypingTarget(event.target)) return;
      const target = event.target as HTMLElement | null;
      if (!inCanvas(target) && target !== window.document.body) return;
      if (target?.closest?.(SPACE_BLOCKERS)) return;
      space.current = true;
      setSpaceHeld(true);
      event.preventDefault();
    }
    function up(event: KeyboardEvent) {
      if (event.code === "Space" && space.current) { space.current = false; setSpaceHeld(false); }
    }
    const blur = () => { space.current = false; setSpaceHeld(false); };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => { window.removeEventListener("keydown", down); window.removeEventListener("keyup", up); window.removeEventListener("blur", blur); };
  }, []);

  /** Call BEFORE the zoom changes so the point under the pointer stays under it afterwards. */
  const rememberAnchor = useCallback((clientX: number, clientY: number) => {
    const node = viewport.current, card = surface.current;
    if (!node || !card) return;
    const view = node.getBoundingClientRect(), face = card.getBoundingClientRect();
    anchor.current = zoomAnchor({ x: clientX, y: clientY }, face, view, px);
  }, [viewport, surface, px]);

  useLayoutEffect(() => {
    const kept = anchor.current;
    anchor.current = null;
    const node = viewport.current, card = surface.current;
    if (!kept || !node || !card) return;
    const next = scrollForAnchor(kept, card.getBoundingClientRect(), node.getBoundingClientRect(), { left: node.scrollLeft, top: node.scrollTop }, px);
    node.scrollLeft = next.left;
    node.scrollTop = next.top;
  }, [px, viewport, surface]);

  /** Capture-phase pointer-down on the viewport: starts a pan and swallows the press when it is a pan gesture. */
  const onPointerDownCapture = useCallback((event: ReactPointerEvent) => {
    const node = viewport.current;
    if (!node || !isPanPress(event, { spaceHeld: space.current, handTool })) return;
    event.preventDefault();
    event.stopPropagation();
    const origin = { left: node.scrollLeft, top: node.scrollTop };
    const start = { x: event.clientX, y: event.clientY };
    const max = { left: node.scrollWidth - node.clientWidth, top: node.scrollHeight - node.clientHeight };
    const move = (next: PointerEvent) => {
      const to = panScroll(origin, start, { x: next.clientX, y: next.clientY }, max);
      node.scrollLeft = to.left;
      node.scrollTop = to.top;
    };
    const end = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  }, [viewport, handTool]);

  return { panning: spaceHeld || handTool, rememberAnchor, onPointerDownCapture };
}
