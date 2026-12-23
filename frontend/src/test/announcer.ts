/** The always-mounted region a `LiveAnnouncer` renders (decision 2178): sr-only, atomic, polite. */
export function announcerRegion(root: ParentNode = document.body): HTMLElement {
  const regions = root.querySelectorAll<HTMLElement>('span.sr-only[role="status"][aria-atomic="true"]');
  if (!regions.length) throw new Error("no LiveAnnouncer region is mounted");
  return regions[regions.length - 1];
}
