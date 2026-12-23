import type { ReactNode } from "react";

/**
 * aud-a11y F6 (WCAG 2.1.1, axe `scrollable-region-focusable`): a box that scrolls a wide table sideways must be
 * reachable by keyboard, or a keyboard or switch user on a phone (or at 200% zoom) cannot reach the hidden columns.
 * A browser only makes a scroll box focusable when something inside it is, and most of these tables are plain text.
 * Named after the table it holds, so the Tab stop says what it scrolls.
 */
export function ScrollRegion({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return <div role="region" aria-label={label} tabIndex={0}
    className={`overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${className}`}>
    {children}
  </div>;
}
