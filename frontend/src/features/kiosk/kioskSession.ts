// In-memory timer/fullscreen helpers. The offline adapter owns encrypted loaded
// leases/packages and explicit key destruction; the Station cookie stays HttpOnly.
// Fullscreen and wake lock are usability controls only; they grant nothing.
import { useEffect, useRef, useState } from "react";

export const KIOSK_IDLE_RESET_MS = 5 * 60 * 1000;
// WCAG 2.2.1 asks for at least 20 seconds to extend a time limit; a slow reader or typist gets 30.
export const IDLE_WARNING_MS = 30 * 1000;
const ACTIVITY_EVENTS = ["pointerdown", "keydown", "touchstart"] as const;
const RELEASE_EVENTS = ["click", "pointerup", "pointercancel", "keyup"] as const;
// A touch screen sends the click some time after the finger is lifted; a press that ends without a click waits this long.
const CLICK_WAIT_MS = 500;

/** True once `expiresAt` (ISO) is within `skewMs` of now, or unparsable. */
export function isExpired(expiresAt: string | null | undefined, now = Date.now(), skewMs = 5000) {
  if (!expiresAt) return true;
  const at = Date.parse(expiresAt);
  return Number.isNaN(at) || at - skewMs <= now;
}

/** Milliseconds until the earlier of the idle limit and the server expiry. */
export function resetDelay(expiresAt: string | null | undefined, now = Date.now(), idleMs = KIOSK_IDLE_RESET_MS) {
  if (!expiresAt) return idleMs;
  const at = Date.parse(expiresAt);
  return Number.isNaN(at) ? 0 : Math.max(0, Math.min(idleMs, at - now));
}

/** Call `onReset` after inactivity, or when the session/lease expiry passes. */
export function useIdleReset(active: boolean, expiresAt: string | null | undefined, onReset: () => void,
  /** The warning is a dialog that closes itself. Without this, the press on it would remove it before the click, which then
   *  lands on whatever is underneath (screens-09-r3 F2). */
  dialogWarning = false) {
  const callback = useRef(onReset);
  const bumpRef = useRef<() => void>(() => undefined);
  const [seconds, setSeconds] = useState<number | null>(null);
  useEffect(() => { callback.current = onReset; }, [onReset]);
  useEffect(() => {
    setSeconds(null);
    if (!active) return undefined;
    let resetTimer: number;
    let warningTimer: number;
    let countdownTimer: number | undefined;
    let warned = false;
    let pressed = false;
    let releaseTimer: number | undefined;
    const clear = () => {
      window.clearTimeout(resetTimer);
      window.clearTimeout(warningTimer);
      window.clearInterval(countdownTimer);
      window.clearTimeout(releaseTimer);
    };
    const schedule = () => {
      clear();
      const delay = resetDelay(expiresAt);
      const deadline = Date.now() + delay;
      resetTimer = window.setTimeout(() => { clear(); setSeconds(null); callback.current(); }, delay);
      warningTimer = window.setTimeout(() => {
        const tick = () => setSeconds(Math.max(0, Math.ceil((deadline - Date.now()) / 1000)));
        warned = true; tick(); countdownTimer = window.setInterval(tick, 1000);
      }, Math.max(0, delay - IDLE_WARNING_MS));
    };
    const bump = () => { setSeconds(null); warned = false; pressed = false; schedule(); };
    bumpRef.current = bump;
    bump();
    // A press while the warning shows counts at once, but the warning stays until the press is over. Taking it away earlier
    // moves the page under the finger, and the click then lands on another button (screens-09-r3 L1).
    // The browser repeats keydown while a key is held, and clicks a focused button at each repeat of Enter. A key that sticks,
    // or has something lying on it, is nobody at the screen: only its first press counts (screens-09-r4 F2). Pointer and
    // touch presses do not repeat, and wheel and movement are not listened to.
    const activity = (event: Event) => {
      if ((event as KeyboardEvent).repeat) return;
      if (!warned) bump(); else if (!dialogWarning) { pressed = true; schedule(); }
    };
    const release = (event: Event) => {
      if (!warned || !pressed) return;
      window.clearTimeout(releaseTimer);
      releaseTimer = window.setTimeout(bump, event.type.startsWith("pointer") ? CLICK_WAIT_MS : 0);
    };
    ACTIVITY_EVENTS.forEach((name) => window.addEventListener(name, activity));
    RELEASE_EVENTS.forEach((name) => window.addEventListener(name, release));
    return () => {
      clear(); bumpRef.current = () => undefined;
      ACTIVITY_EVENTS.forEach((name) => window.removeEventListener(name, activity));
      RELEASE_EVENTS.forEach((name) => window.removeEventListener(name, release));
    };
  }, [active, expiresAt, dialogWarning]);
  return { seconds, onKeep: () => bumpRef.current() };
}

/** Best-effort fullscreen + screen wake lock; failures are silently ignored. */
export async function enterKioskMode() {
  try { await document.documentElement.requestFullscreen?.(); } catch { /* not allowed */ }
  try {
    const wakeLock = (navigator as Navigator & { wakeLock?: { request: (type: "screen") => Promise<unknown> } }).wakeLock;
    await wakeLock?.request("screen");
  } catch { /* unsupported */ }
}
