import { useEffect, useState } from "react";
import { LogoLoader } from "../LogoLoader";
import { useReducedMotion } from "./DelightProvider";
import { PATCH, PATCH_WALK_DELAY_MS } from "./patchArt";
import { usePatchAllowed, usePatchTheme } from "./usePatch";
import "./patch.css";

// Module-wide hand-off: set while any loader shows Patch and for a moment after the last one goes, so
// the next loader of a chain (app start -> lazy route, `/` -> `/m/<slug>`) starts on Patch at once
// instead of going back to the box. Patch and the box hand off once, never flicker.
const HAND_OFF_MS = 300;
let walkers = 0;
let patchShowing = false;
let handOffTimer: number | undefined;

function holdWalk() {
  walkers += 1;
  patchShowing = true;
  window.clearTimeout(handOffTimer);
}

function releaseWalk() {
  walkers -= 1;
  if (walkers === 0) handOffTimer = window.setTimeout(() => { patchShowing = false; }, HAND_OFF_MS);
}

/**
 * The loader for a whole page (app start, a lazy route): the box loader first, and Patch's walk loop
 * in its place once the load has lasted about a second, so fast loads never flash Patch and the two
 * never sit together. Panels and buttons keep `LogoLoader` / `BoxSpinner`. Where Patch may not show
 * (delight off, kiosk, display/TV and staff routes) it stays the box. Keeps the `role="status"` label;
 * the walk is decorative and a still frame under reduced motion. Its sheet is fetched only once the
 * delay has passed (fast loads download nothing) and swapped in only once decoded, so the box stays
 * until Patch can be drawn; if the sheet cannot be decoded, the box stays.
 */
export function PatchWalkLoader({ label, className = "min-h-dvh content-center" }: { label: string; className?: string }) {
  const allowed = usePatchAllowed();
  const theme = usePatchTheme();
  const reduced = useReducedMotion();
  const sheet = PATCH.walkRight[theme];
  const [ready, setReady] = useState(() => patchShowing);
  useEffect(() => {
    if (!allowed || ready) return;
    let live = true;
    const timer = window.setTimeout(() => {
      const image = new Image();
      image.src = sheet;
      if (typeof image.decode !== "function") return;
      image.decode().then(() => { if (live) setReady(true); }, () => undefined);
    }, PATCH_WALK_DELAY_MS);
    return () => { live = false; window.clearTimeout(timer); };
  }, [allowed, ready, sheet]);
  const showing = allowed && ready;
  useEffect(() => {
    if (!showing) return;
    holdWalk();
    return releaseWalk;
  }, [showing]);
  if (!showing) return <LogoLoader label={label} className={className} />;
  return <div role="status" aria-label={label} className={`grid w-full place-items-center gap-2 ${className}`}>
    <span aria-hidden="true" data-patch="walk" data-walking={reduced ? undefined : ""} className="sw-patch-walk"
      style={{ backgroundImage: `url(${sheet})` }} />
    <span className="sr-only">{label}</span>
  </div>;
}
