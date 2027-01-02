import { useEffect, useState } from "react";
import { agreeToLeave } from "../../../lib/unsavedWork";

const GIVE_UP_MS = 10_000;

/** Sends the browser to another page and reports `leaving` until it is gone, so the button that did it stays busy.
 *  Back can restore this page from memory, and a stopped load leaves it open: the button then works again. */
export function useLeavingPage() {
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    if (!leaving) return;
    const stay = () => setLeaving(false);
    const timer = window.setTimeout(stay, GIVE_UP_MS);
    window.addEventListener("pageshow", stay);
    return () => { window.clearTimeout(timer); window.removeEventListener("pageshow", stay); };
  }, [leaving]);
  return { leaving, leave: (href: string) => { setLeaving(true); agreeToLeave(); window.location.assign(href); } };
}
