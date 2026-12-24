import { ph, t } from "@lingui/core/macro";
import { MapPin } from "lucide-react";

export type Venue = { location?: string | null; venue_address?: string | null; venue_map_url?: string | null;
  delivery_mode?: "in_person" | "online" | "hybrid" | null };

/** Directions for an outside venue: the organiser's own map link wins, otherwise a map search for the address. */
export function venueMapHref(venue: Venue) {
  const link = venue.venue_map_url?.trim();
  if (link && /^https:\/\//i.test(link)) return link;
  const query = [venue.location, venue.venue_address].map(part => part?.trim()).filter(Boolean).join(", ");
  return venue.venue_address?.trim() ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}` : null;
}

export const hasVenueDetails = (venue: Venue) => Boolean(venue.venue_address?.trim() || venue.venue_map_url?.trim());

/** persona-fx-public F7 / r2 F5: the space's accessibility notes apply only when the event is held at the space itself:
 * never for an outside venue, and never for an online-only event, which has no building. */
export const spaceAccessibilityNotes = (venue: Venue, notes?: string) =>
  hasVenueDetails(venue) || venue.delivery_mode === "online" ? "" : notes?.trim() ?? "";

/** The "Where" block on the public event page (parity E-F3, E-B7 venue fields). Renders nothing without details. */
export function EventVenueDetails({ venue, accessibilityNotes, spaceName }: { venue: Venue; accessibilityNotes?: string; spaceName?: string }) {
  const notes = spaceAccessibilityNotes(venue, accessibilityNotes);
  if (!hasVenueDetails(venue) && !notes) return null;
  const href = venueMapHref(venue);
  return <div className="grid gap-2">
    {venue.location ? <p className="font-semibold text-ink">{venue.location}</p> : null}
    {venue.venue_address ? <p className="whitespace-pre-line text-muted">{venue.venue_address}</p> : null}
    {href ? <a className="inline-flex min-h-11 w-fit items-center gap-2 font-semibold text-brand-ink underline-offset-4 hover:underline" href={href} target="_blank" rel="noopener noreferrer">
      <MapPin size={18} aria-hidden="true" />{t`Get directions`}<span className="sr-only">{" "}{t`(opens in a new tab)`}</span></a> : null}
    {notes ? <div className="grid gap-1"><h3 className="text-sm font-semibold text-ink">{spaceName ? t`Accessibility at ${ph({ spaceName })}` : t`Accessibility`}</h3><p className="whitespace-pre-line text-muted">{notes}</p></div> : null}
  </div>;
}
