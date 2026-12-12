import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** `?settings=open` and other query parameters of a console destination. */
export function withQuery(href: string, query?: Record<string, string>) {
  const search = query ? new URLSearchParams(query).toString() : "";
  return search ? `${href}${href.includes("?") ? "&" : "?"}${search}` : href;
}

const FOCUSABLE = "input, select, textarea, button, a[href], [tabindex]";
const HIGHLIGHT = ["outline-2", "outline-offset-4", "outline-focus", "rounded-control"];

/**
 * Put the person on the setting itself (decision 1093). A field takes focus; anything else (a
 * heading, a section) is made programmatically focusable and outlined for a moment, so a
 * keyboard or screen-reader user lands where a sighted mouse user would look.
 */
export function focusSettingTarget(id: string): boolean {
  const target = document.getElementById(id);
  if (!target) return false;
  target.scrollIntoView?.({ block: "center" });
  if (!target.matches(FOCUSABLE)) {
    target.tabIndex = -1;
    target.classList.add(...HIGHLIGHT);
    window.setTimeout(() => target.classList.remove(...HIGHLIGHT), 2500);
  }
  target.focus({ preventScroll: true });
  return document.activeElement === target;
}

/**
 * On a settings page, a `#<id>` in the URL (a search result for one field) focuses that element
 * once it renders. Editors load their own data, so the field may appear a little after the
 * page: poll briefly instead of giving up on the first frame.
 */
export function useSettingDeepLink(enabled = true) {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (!enabled || !hash || hash.length < 2) return;
    let id = "";
    try { id = decodeURIComponent(hash.slice(1)); } catch { return; }
    let tries = 0;
    let timer = 0;
    const attempt = () => {
      if (focusSettingTarget(id) || ++tries > 30) return;
      timer = window.setTimeout(attempt, 100);
    };
    // Start after the shell's own route-change focus (AppShell focuses #main-content in a frame), or it would win.
    timer = window.setTimeout(attempt, 120);
    return () => window.clearTimeout(timer);
  }, [enabled, pathname, hash]);
}
