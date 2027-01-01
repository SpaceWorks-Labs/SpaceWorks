import { useEffect, useRef, useState } from "react";
import { Footprints } from "lucide-react";
import { useReducedMotion } from "./DelightProvider";
import { WOKU, WOKU_POSES, WOKU_WALK } from "./wokuArt";
import { useWokuTheme } from "./useWoku";
import "./woku.css";

// The walk sheets and their timing live in the shared art map (wokuArt.ts); re-exported for the tests.
export { WOKU };

type Facing = "left" | "right";
type Print = { id: number; x: number; facing: Facing };
const WIDTH = 128; // half the 256 px frame: crisp on 2x screens, never upscaled
const SPEED = 0.18; // px per ms, a brisk walk
const WANDER_AFTER = 4000; // idle ms before Woku strolls off on its own
const NAP_AFTER = 15000; // idle ms before Woku naps on walk frame 6 (eyes closed, as drawn)
const STROLL = 360; // px: the one walk he takes unasked lasts 2 s, so nothing moves on its own for long (WCAG 2.2.2)
const PRINT_EVERY = 40; // px walked between boot prints
const MAX_PRINTS = 6;

/**
 * The 404 page's pet. Woku stands shrugging in his "lost-page" pose, then walks along the bottom of the screen towards the pointer or a tap,
 * using the approved left-facing sheet when heading left (never a CSS flip), takes one short
 * stroll when left alone and then naps. Decorative only: hidden from assistive tech, no pointer events; under reduced
 * motion he never leaves the lost-page still. The behaviour is adapted from AGPL-3.0 code; the attribution is in NOTICE.
 */
export function NotFoundWoku() {
  const reduced = useReducedMotion();
  // Only the current theme's sheet is set, so only it downloads.
  const theme = useWokuTheme();
  const body = useRef<HTMLDivElement>(null);
  const [facing, setFacing] = useState<Facing>("right");
  const [napping, setNapping] = useState(false);
  const [moved, setMoved] = useState(false);
  const [prints, setPrints] = useState<Print[]>([]);

  useEffect(() => {
    if (reduced) return;
    const limit = () => Math.max(0, window.innerWidth - WIDTH);
    let x = Math.min(limit(), window.innerWidth * 0.15), target = x;
    let last: number | null = null, lastInput = 0, stride = 0, travelled = 0, nextPrint = 0, raf = 0;
    let face: Facing = "right", asleep = false, strolled = false;
    // Positions and frames are written straight to the DOM each frame; React state changes
    // only when the facing, the nap or the boot prints change.
    const aim = (centre: number) => {
      target = Math.max(0, Math.min(limit(), centre - WIDTH / 2));
      if (Math.abs(target - x) < 2) return;
      setMoved(true);
      const next: Facing = target < x ? "left" : "right";
      if (next !== face) { face = next; setFacing(next); }
    };
    const follow = (event: PointerEvent) => {
      lastInput = last ?? 0;
      strolled = false;
      if (asleep) { asleep = false; setNapping(false); }
      aim(event.clientX);
    };
    const tick = (now: number) => {
      const dt = last === null ? 0 : Math.min(64, now - last);
      if (last === null) lastInput = now;
      last = now;
      const idle = now - lastInput, arrived = Math.abs(target - x) < 0.5;
      if (arrived && !asleep && idle > NAP_AFTER) { asleep = true; setNapping(true); }
      else if (arrived && !asleep && !strolled && idle > WANDER_AFTER) { strolled = true; aim(x + WIDTH / 2 + (Math.random() < 0.5 ? -STROLL : STROLL)); }
      const step = Math.sign(target - x) * Math.min(Math.abs(target - x), SPEED * dt);
      x += step;
      let frame = asleep ? WOKU_WALK.napFrame : 0;
      if (step !== 0) {
        stride += dt; travelled += Math.abs(step);
        frame = Math.floor(stride / WOKU_WALK.frameMs) % WOKU_WALK.frames;
        if (travelled >= PRINT_EVERY) {
          travelled = 0;
          const print = { id: nextPrint++, x: x + WIDTH / 2, facing: face };
          setPrints(list => [...list.slice(1 - MAX_PRINTS), print]);
        }
      }
      if (body.current) {
        body.current.style.transform = `translateX(${x}px)`;
        body.current.style.setProperty("--sw-woku-frame", `${-frame * WIDTH}px`);
      }
      raf = requestAnimationFrame(tick);
    };
    window.addEventListener("pointermove", follow, { passive: true });
    window.addEventListener("pointerdown", follow, { passive: true });
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", follow);
      window.removeEventListener("pointerdown", follow);
    };
  }, [reduced]);

  const walkSheet = (facing === "left" ? WOKU.walkLeft : WOKU.walkRight)[theme];
  return <div aria-hidden="true" className="sw-woku-pet" data-woku="pet">
    {prints.map(print => <Footprints key={print.id} size={14} className="sw-woku-print"
      style={{ left: print.x - 7, rotate: print.facing === "left" ? "-90deg" : "90deg" }} />)}
    <div ref={body} className="sw-woku-pet-body" data-facing={facing} data-napping={napping ? "" : undefined}
      style={reduced ? { left: "50%", transform: "translateX(-50%)" } : undefined}>
      {moved && !reduced ? <span className="sw-woku-pet-sprite" style={{ backgroundImage: `url(${walkSheet})` }} />
        : <img alt="" className="sw-woku-pet-still" src={WOKU_POSES["lost-page"][theme]} width={96} height={96} draggable={false} />}
      {napping ? <span className="sw-woku-z">z</span> : null}
    </div>
  </div>;
}
