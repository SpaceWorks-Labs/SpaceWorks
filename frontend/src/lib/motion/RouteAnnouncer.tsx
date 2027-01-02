import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";

// The content regions a page can own: the app shell and every standalone layout use
// `#main-content`; the hub and docs sites keep their own ids. Each carries tabIndex={-1}.
const TARGETS = ["#main-content", "#hub-main", "#docs-main"];
const POLL_MS = 100;
// A lazy route shows a loader before its heading exists; give the chunk about three seconds.
const MAX_POLLS = 30;

function contentRegion(): HTMLElement | null {
  for (const selector of TARGETS) {
    const element = document.querySelector<HTMLElement>(selector);
    if (element) return element;
  }
  return null;
}

function pageName(region: HTMLElement | null): string {
  const heading = (region ?? document).querySelector("h1")?.textContent?.replace(/\s+/g, " ").trim();
  return heading || document.title.trim();
}

/**
 * Mount once inside the router. After a client-side page change it says the new page's name in a
 * polite live region (a single-page app otherwise changes silently for screen-reader users), and
 * moves focus to the page's content region so the next Tab starts there instead of on the link
 * that was just pressed (or on <body>, when that link unmounted). Inside the app shell the shell
 * has normally done this already, a frame after its drawer closed, so the check below finds
 * focus in the region and leaves it; the same check leaves an autofocused field alone. Nothing
 * moves while a modal dialog is open. Query-string and hash changes (filters, tabs, in-page
 * anchors) are not page changes and are ignored.
 */
export function RouteAnnouncer() {
  const { pathname } = useLocation();
  const previous = useRef(pathname);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    setMessage("");
    let polls = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const settle = () => {
      const region = contentRegion();
      if (!region?.querySelector("h1") && ++polls < MAX_POLLS) { timer = setTimeout(settle, POLL_MS); return; }
      const dialogOpen = Boolean(document.querySelector('[aria-modal="true"]'));
      if (region?.getAttribute("tabindex") === "-1" && !dialogOpen && !region.contains(document.activeElement)) {
        region.focus({ preventScroll: true });
      }
      setMessage(pageName(region));
    };
    timer = setTimeout(settle, POLL_MS);
    return () => clearTimeout(timer);
  }, [pathname]);
  return <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{message}</div>;
}
