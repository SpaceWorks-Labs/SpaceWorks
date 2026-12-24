import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { OverlayPortal } from "../../components/ui/OverlayPortal";
import { consumePendingRestore, focusFirstDialogElement, getSnapshot, popDialog, pushDialog, subscribe, trapDialogFocus } from "../../components/ui/dialogFocus";

/** The one warning before a shared screen signs the last person out: on the desk and on every page reached from it.
 *  It is a dialog above every other dialog, so it is seen, read out and reachable by keyboard while one is open; closing
 *  it gives the focus back (screens-09-r2 F3). */
export function SharedScreenWarning({ seconds, onKeep }: { seconds: number; onKeep: () => void }) {
  const id = useId();
  const layer = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const [token, setToken] = useState<symbol | null>(null);
  const top = useSyncExternalStore(subscribe, getSnapshot) === token && token !== null;
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const mine = pushDialog({ previousFocus, getPanel: () => panel.current, getLayer: () => layer.current });
    setToken(mine);
    return () => popDialog(mine);
  }, []);
  useEffect(() => {
    if (!top || !panel.current) return undefined;
    consumePendingRestore(panel.current);
    if (!panel.current.contains(document.activeElement)) focusFirstDialogElement(panel.current);
    const trap = (event: KeyboardEvent) => { if (panel.current) trapDialogFocus(event, panel.current); };
    document.addEventListener("keydown", trap);
    return () => document.removeEventListener("keydown", trap);
  }, [top]);
  // It closes only when the key is let go again: on the way down the focus would already be back in the form, and the same
  // press would send it, or close the dialog underneath (screens-09-r3 F2).
  const keep = useRef(onKeep); keep.current = onKeep;
  useEffect(() => {
    let held = "";
    const stop = (event: KeyboardEvent) => { event.preventDefault(); event.stopImmediatePropagation(); };
    const down = (event: KeyboardEvent) => {
      if (event.key !== "Escape" && !(event.key === "Enter" && button.current?.contains(event.target as Node))) return;
      stop(event);
      // A key held since before the warning came is not an answer to it (screens-09-r4 F2).
      if (!event.repeat) held = event.key;
    };
    const up = (event: KeyboardEvent) => { if (held && event.key === held) { stop(event); keep.current(); } };
    window.addEventListener("keydown", down, true);
    window.addEventListener("keyup", up, true);
    return () => { window.removeEventListener("keydown", down, true); window.removeEventListener("keyup", up, true); };
  }, []);
  return <OverlayPortal independent>
    {/* Above dialogs (z-50), the camera (z-100) and the username step (z-1000). */}
    <div ref={layer} className="fixed inset-0 flex items-end justify-center bg-scrim/40 p-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:items-center" style={{ zIndex: 1100 }}
      onClick={event => { event.stopPropagation(); if (event.target === event.currentTarget) onKeep(); }}>
      <div ref={panel} role="alertdialog" aria-modal="true" aria-labelledby={`${id}-title`} aria-describedby={`${id}-body`} tabIndex={-1}
        className="desk-panel shadow-overlay grid max-h-full w-full max-w-lg gap-4 overflow-y-auto p-5">
        <h2 id={`${id}-title`} className="title-panel break-words">{t`Are you still there?`}</h2>
        <p id={`${id}-body`} className="text-sm text-muted">{t`You are about to be signed out because nobody is using this shared screen. Anything you typed will be cleared.`}</p>
        {/* The ticking number is not live: the dialog's own text already said it once. */}
        <p className="text-base font-medium text-ink tabular-nums">{plural(ph({ seconds }), { one: "Signing out in # second.", other: "Signing out in # seconds." })}</p>
        <button ref={button} type="button" className="desk-button-primary w-full sm:w-auto sm:justify-self-end" onClick={onKeep}>{t`Keep working`}</button>
      </div>
    </div>
  </OverlayPortal>;
}
