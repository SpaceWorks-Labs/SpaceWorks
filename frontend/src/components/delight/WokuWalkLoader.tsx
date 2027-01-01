import { useEffect, useState } from "react";
import { LogoLoader } from "../LogoLoader";
import { useReducedMotion } from "./DelightProvider";
import { WOKU, WOKU_POSES, WOKU_WALK_DELAY_MS } from "./wokuArt";
import { useWokuAllowed, useWokuTheme } from "./useWoku";
import "./woku.css";

// Module-wide hand-off: set while any loader shows Woku and for a moment after the last one goes, so
// the next loader of a chain (app start -> lazy route, `/` -> `/m/<slug>`) starts on Woku at once
// instead of going back to the box. Woku and the box hand off once, never flicker.
const HAND_OFF_MS = 300;
let walkers = 0;
let wokuShowing = false;
let handOffTimer: number | undefined;

function holdWalk() {
  walkers += 1;
  wokuShowing = true;
  window.clearTimeout(handOffTimer);
}

function releaseWalk() {
  walkers -= 1;
  if (walkers === 0) handOffTimer = window.setTimeout(() => { wokuShowing = false; }, HAND_OFF_MS);
}

/**
 * The loader for a whole page (app start, a lazy route): the box loader first, and Woku's walk loop
 * in its place once the load has lasted about a second, so fast loads never flash Woku and the two
 * never sit together. Panels and buttons keep `LogoLoader` / `BoxSpinner`. Where Woku may not show
 * (delight off, kiosk, display/TV and staff routes) it stays the box. Keeps the `role="status"` label;
 * Woku is decorative, and under reduced motion he is the thinking still. His file is fetched only once the
 * delay has passed (fast loads download nothing) and swapped in only once decoded, so the box stays
 * until Woku can be drawn; if it cannot be decoded, the box stays.
 */
export function WokuWalkLoader({ label, className = "min-h-dvh content-center" }: { label: string; className?: string }) {
  const allowed = useWokuAllowed();
  const theme = useWokuTheme();
  const reduced = useReducedMotion();
  // Reduced motion shows the "thinking" still instead of the walk.
  const art = (reduced ? WOKU_POSES.thinking : WOKU.walkRight)[theme];
  const [ready, setReady] = useState(() => wokuShowing);
  useEffect(() => {
    if (!allowed || ready) return;
    let live = true;
    const timer = window.setTimeout(() => {
      const image = new Image();
      image.src = art;
      if (typeof image.decode !== "function") return;
      image.decode().then(() => { if (live) setReady(true); }, () => undefined);
    }, WOKU_WALK_DELAY_MS);
    return () => { live = false; window.clearTimeout(timer); };
  }, [allowed, ready, art]);
  const showing = allowed && ready;
  useEffect(() => {
    if (!showing) return;
    holdWalk();
    return releaseWalk;
  }, [showing]);
  if (!showing) return <LogoLoader label={label} className={className} />;
  return <div role="status" aria-label={label} className={`grid w-full place-items-center gap-2 ${className}`}>
    {reduced ? <img alt="" aria-hidden="true" data-woku="thinking" src={art} width={112} height={112} draggable={false} />
      : <span aria-hidden="true" data-woku="walk" className="sw-woku-walk" style={{ backgroundImage: `url(${art})` }} />}
    <span className="sr-only">{label}</span>
  </div>;
}
