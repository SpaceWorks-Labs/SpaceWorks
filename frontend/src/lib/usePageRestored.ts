import { useEffect, useRef } from "react";

/** Runs when Back restores the page from the browser's cache with its state intact, for example from a hosted checkout. */
export function usePageRestored(onRestore: () => void) {
  const latest = useRef(onRestore);
  useEffect(() => { latest.current = onRestore; });
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) latest.current(); };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);
}
