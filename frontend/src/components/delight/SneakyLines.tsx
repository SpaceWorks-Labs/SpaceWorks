import { t } from "@lingui/core/macro";
import { useEffect } from "react";
import { toast } from "../ui/toastStore";

// Easter-egg one-liner. It sits behind the eggs flag and never runs on kiosk, scanner,
// checkout or payment paths. "Once per session" is remembered in sessionStorage when it is
// available and in memory otherwise.
const SUDO_KEY = "sw.delight.sudo-make";
const seen = new Set<string>();
function once(key: string) {
  if (seen.has(key)) return false;
  try { if (window.sessionStorage.getItem(key)) { seen.add(key); return false; } } catch { /* storage blocked */ }
  return true;
}
function remember(key: string) {
  seen.add(key);
  try { window.sessionStorage.setItem(key, "1"); } catch { /* storage blocked */ }
}
const isSearch = (target: EventTarget | null): target is HTMLInputElement => target instanceof HTMLInputElement
  && (target.type === "search" || target.getAttribute("role") === "searchbox" || Boolean(target.closest("[role='search']")));

/** Typing `sudo make` into any search box answers "Okay." through the shared toast, once a session. */
export function SudoMake({ allowed }: { allowed: boolean }) {
  useEffect(() => {
    if (!allowed) return;
    const typed = (event: Event) => {
      if (!isSearch(event.target) || event.target.value.trim().toLowerCase() !== "sudo make" || !once(SUDO_KEY)) return;
      remember(SUDO_KEY);
      toast(t`Okay.`, { tone: "info", duration: 4000 });
    };
    document.addEventListener("input", typed, true);
    return () => document.removeEventListener("input", typed, true);
  }, [allowed]);
  return null;
}
