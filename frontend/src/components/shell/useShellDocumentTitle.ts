import { t } from "@lingui/core/macro";
import { useEffect } from "react";
import type { ShellItem, ShellSection } from "./types";

/** Marks that the shell owns `document.title`, so tenant branding does not overwrite it. */
export const SHELL_TITLE_MARKER = "data-spaceworks-shell-title";

function findLabel(items: ShellItem[], key: string): string | undefined {
  for (const item of items) {
    if (item.key === key) return item.label;
    const child = item.children ? findLabel(item.children, key) : undefined;
    if (child) return child;
  }
  return undefined;
}

export function activeNavLabel(nav: ShellSection[], activeKey: string) {
  return findLabel(nav.flatMap(section => [...section.items, ...section.more ?? []]), activeKey);
}

/** WCAG 2.4.2: every staff and member screen gets its own tab title ("Requests · Fab Lab").
 * A routed page that renders `PageMetadata` keeps its more specific title. The previous
 * title is restored when the shell unmounts or the active destination changes. */
export function useShellDocumentTitle(nav: ShellSection[], activeKey: string, spaceName?: string) {
  const label = activeNavLabel(nav, activeKey);
  useEffect(() => {
    if (!label || document.head.querySelector("[data-spaceworks-page-metadata]")) return;
    const previous = document.title;
    const space = spaceName || previous;
    const marker = document.createElement("meta");
    marker.setAttribute(SHELL_TITLE_MARKER, "true");
    document.head.appendChild(marker);
    document.title = space && space !== label ? t`${label} · ${space}` : label;
    return () => { marker.remove(); document.title = previous; };
  }, [label, spaceName]);
}
