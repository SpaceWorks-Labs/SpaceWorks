import { createElement, useCallback, useRef, type HTMLAttributes, type ReactNode, type RefObject } from "react";
import { useAnnouncedText } from "./EmptyState";

type StatusTag = "p" | "div" | "span" | "li" | "section" | "output" | "strong" | "small" | "td" | "dd" | "em" | "b" | "aside"
  | "footer" | "header" | "ul" | "ol";

export type LiveStatusProps = HTMLAttributes<HTMLElement> & {
  as?: StatusTag;
  children?: ReactNode;
  /** An error: `role="alert"` is read on insertion by itself, so it is not sent to the announcer (aud-a11y-r2 F4). */
  alert?: boolean;
  /** For a result that also takes focus (React 19 passes `ref` as a prop). */
  ref?: RefObject<HTMLElement | null> | ((element: HTMLElement | null) => void);
};

/** Text a status does not speak: control names, an alert that speaks for itself, and hidden text (aud-a11y-r2 F5). */
const SILENT = 'button, select, textarea, [role="alert"], [aria-hidden="true"], [hidden]';

/** The element's text as one line; text nodes are joined with spaces so two paragraphs never run together. */
export function spokenText(element: HTMLElement) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT, { acceptNode: node => {
    const silent = node.parentElement?.closest(SILENT);
    return silent && element.contains(silent) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
  } });
  const parts: string[] = [];
  for (let text = walker.nextNode(); text; text = walker.nextNode()) parts.push(text.textContent ?? "");
  return parts.join(" ").replace(/\s+/g, " ").replace(/ ([.,;:!?…])/g, "$1").trim();
}

/**
 * A status message that may mount together with its text (decision 2178, WCAG 2.2 SC 4.1.3). A live region created
 * with its message is usually never read, so the text is handed to the nearest `LiveAnnouncer`, whose region is always
 * mounted and only changes its text. The element keeps `role="status"` for its meaning, with `aria-live="off"` so the
 * message is heard once, from the announcer. With no announcer above it (a bare unit test), it is its own polite region.
 */
export function LiveStatus({ as = "p", alert = false, children, ref, ...rest }: LiveStatusProps) {
  const node = useRef<HTMLElement | null>(null);
  const attach = useCallback((element: HTMLElement | null) => {
    node.current = element;
    if (typeof ref === "function") ref(element);
    else if (ref) ref.current = element;
  }, [ref]);
  // Gone from the screen, or changed, means taken back out of the announcer, so nothing stale is left to read.
  const announced = useAnnouncedText(() => (node.current && !alert ? spokenText(node.current) : ""));
  if (alert) return createElement(as, { ...rest, role: "alert", ref: attach }, children);
  const live = announced ? { "aria-live": "off" as const } : {};
  return createElement(as, { ...rest, ...live, role: "status", ref: attach }, children);
}
