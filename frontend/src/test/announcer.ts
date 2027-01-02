/** Selects the always-mounted region a `LiveAnnouncer` renders (decision 2178). */
export const ANNOUNCER = "[data-live-announcer]";
/** Testing Library `ignore` option that skips the announcer's copy of a message, for text queries. */
export const IGNORE_ANNOUNCER = `script, style, ${ANNOUNCER}, ${ANNOUNCER} *`;

/** The innermost (last) announcer region under `root`. */
export function announcerRegion(root: ParentNode = document.body): HTMLElement {
  const regions = root.querySelectorAll<HTMLElement>(ANNOUNCER);
  if (!regions.length) throw new Error("no LiveAnnouncer region is mounted");
  return regions[regions.length - 1];
}

/** The page's own `role="status"` nodes, without the announcer regions that repeat their text. */
export function ownStatuses(root: ParentNode = document.body): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>('[role="status"]')).filter(node => !node.matches(ANNOUNCER));
}

/** The one own status node under `root`; fails like `getByRole` when there is none or more than one. */
export function ownStatus(root: ParentNode = document.body): HTMLElement {
  const nodes = ownStatuses(root);
  if (nodes.length !== 1) throw new Error(`expected one status node, found ${nodes.length}`);
  return nodes[0];
}

/** What an announcer region is asked to read over time: every added message, in order, and what it holds now. */
export type AnnouncerLog = { said: string[]; holds: () => string[]; stop: () => void };

/**
 * Listens to the region the way a screen reader does: an added node is one announcement. Start it before the action, so
 * a silent announcer (an empty `said`) or a repeated one (the same text twice) fails the test (aud-a11y-r2 F1-F3).
 */
export function listenToAnnouncer(region: HTMLElement = announcerRegion()): AnnouncerLog {
  const said: string[] = [];
  const observer = new MutationObserver(records => {
    for (const record of records) record.addedNodes.forEach(node => {
      const text = node.textContent?.replace(/\s+/g, " ").trim();
      if (text) said.push(text);
    });
  });
  observer.observe(region, { childList: true, subtree: true });
  return { said, holds: () => Array.from(region.children, child => child.textContent?.trim() ?? ""), stop: () => observer.disconnect() };
}
