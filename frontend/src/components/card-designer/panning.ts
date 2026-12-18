// Pan and zoom-toward-the-cursor maths for the zoomed canvas (pure, so it is testable). The viewport is a scroll box;
// panning moves its scroll offsets, and zooming keeps the millimetre under the pointer under the pointer.

/** Is this pointer press a pan gesture? Space held, the middle button, or the Hand tool being on. */
export function isPanPress(event: { button: number }, state: { spaceHeld: boolean; handTool: boolean }): boolean {
  return event.button === 1 || state.spaceHeld || state.handTool;
}

/** The scroll offsets after dragging from `start` to `now`: the content follows the pointer. */
export function panScroll(origin: { left: number; top: number }, start: { x: number; y: number }, now: { x: number; y: number },
  max: { left: number; top: number } = { left: Infinity, top: Infinity }) {
  const clamp = (value: number, high: number) => Math.max(0, Math.min(high, value));
  return { left: clamp(origin.left - (now.x - start.x), max.left), top: clamp(origin.top - (now.y - start.y), max.top) };
}

/** What stays fixed while zooming: the card point (mm) under the pointer and where the pointer sits inside the viewport. */
export type ZoomAnchor = { mmX: number; mmY: number; viewX: number; viewY: number };

export function zoomAnchor(pointer: { x: number; y: number }, surface: { left: number; top: number }, viewport: { left: number; top: number },
  px: number): ZoomAnchor {
  return { mmX: (pointer.x - surface.left) / px, mmY: (pointer.y - surface.top) / px, viewX: pointer.x - viewport.left, viewY: pointer.y - viewport.top };
}

/** The scroll offsets that put the anchored millimetre back under the pointer after `px` changed (`surface` is measured after the change). */
export function scrollForAnchor(anchor: ZoomAnchor, surface: { left: number; top: number }, viewport: { left: number; top: number },
  scroll: { left: number; top: number }, px: number) {
  const wantedX = viewport.left + anchor.viewX, wantedY = viewport.top + anchor.viewY;
  const nowX = surface.left + anchor.mmX * px, nowY = surface.top + anchor.mmY * px;
  return { left: Math.max(0, scroll.left + (nowX - wantedX)), top: Math.max(0, scroll.top + (nowY - wantedY)) };
}
