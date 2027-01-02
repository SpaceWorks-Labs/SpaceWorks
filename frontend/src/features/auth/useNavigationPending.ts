import { useEffect, useState } from "react";

/**
 * Which provider button is leaving the page. Back can restore the page from the browser's cache with its
 * state intact, so a restored page clears the mark; otherwise the button would stay disabled until a reload.
 */
export function useNavigationPending() {
  const [pending, setPending] = useState("");
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) setPending(""); };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);
  return [pending, setPending] as const;
}
