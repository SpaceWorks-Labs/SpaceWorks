// Every face a badge prints, in print order: the front, then the back of a two-sided studio badge (a badge made in the
// card studio may have a back; a structured badge is one-sided). The faces are siblings, so the print shell takes each
// as its own page, ready for a duplex printer.
import { DeskBadgeFace } from "./DeskBadgeFace";
import type { DeskBadge, DeskBundle, DeskDesign } from "./deskBadgeApi";

export const hasBackFace = (design: DeskDesign) => !design.settings && Boolean(design.document.back_enabled && design.document.back);

export function DeskBadgeFaces({ badge, design, logos, pxPerMm }: { badge: DeskBadge; design: DeskDesign; logos: DeskBundle["logos"]; pxPerMm: number }) {
  return <><DeskBadgeFace badge={badge} design={design} logos={logos} pxPerMm={pxPerMm} />
    {hasBackFace(design) ? <DeskBadgeFace badge={badge} design={design} logos={logos} pxPerMm={pxPerMm} face="back" /> : null}</>;
}
