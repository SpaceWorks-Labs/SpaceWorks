import { createElement, useCallback, useEffect, useRef, type HTMLAttributes, type ReactNode, type RefObject } from "react";
import { useAnnouncementWithdraw, useAnnouncer } from "./EmptyState";

type StatusTag = "p" | "div" | "span" | "li" | "section" | "output" | "strong" | "small" | "td" | "dd" | "em" | "b" | "aside"
  | "footer" | "header" | "ul" | "ol";

export type LiveStatusProps = HTMLAttributes<HTMLElement> & {
  as?: StatusTag;
  children?: ReactNode;
  /** For a result that also takes focus (React 19 passes `ref` as a prop). */
  ref?: RefObject<HTMLElement | null> | ((element: HTMLElement | null) => void);
};

/** The element's text as one line; text nodes are joined with spaces so two paragraphs never run together. */
function spokenText(element: HTMLElement) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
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
export function LiveStatus({ as = "p", children, ref, ...rest }: LiveStatusProps) {
  const announce = useAnnouncer();
  const withdraw = useAnnouncementWithdraw();
  const node = useRef<HTMLElement | null>(null);
  const attach = useCallback((element: HTMLElement | null) => {
    node.current = element;
    if (typeof ref === "function") ref(element);
    else if (ref) ref.current = element;
  }, [ref]);
  const said = useRef("");
  useEffect(() => {
    const text = node.current ? spokenText(node.current) : "";
    if (text === said.current) return;
    if (said.current) withdraw?.(said.current);
    if (text) announce?.(text);
    said.current = text;
  });
  // Gone from the screen means gone from the announcer too, so nothing stale is left to read.
  useEffect(() => () => { if (said.current) withdraw?.(said.current); }, [withdraw]);
  const live = announce ? { "aria-live": "off" as const } : {};
  return createElement(as, { ...rest, ...live, role: "status", ref: attach }, children);
}
