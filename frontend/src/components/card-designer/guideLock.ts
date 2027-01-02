// "Lock guides": an editor-only switch (never saved) that stops guide lines being dragged, nudged or removed on the canvas.
// A context, so the Page panel's toggle and the canvas share it without threading props through the shared side panel.
import { createContext, useContext, useRef } from "react";

export type GuideLock = { locked: boolean; setLocked: (locked: boolean) => void };
export const GuideLockContext = createContext<GuideLock>({ locked: false, setLocked: () => undefined });

export const useGuideLock = () => useContext(GuideLockContext);

/** The lock as a ref, so long-lived window listeners always read the current value. */
export function useGuideLockRef() {
  const { locked } = useContext(GuideLockContext);
  const ref = useRef(locked);
  ref.current = locked;
  return ref;
}
