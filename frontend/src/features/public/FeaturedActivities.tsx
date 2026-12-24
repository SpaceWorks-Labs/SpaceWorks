import { t } from "@lingui/core/macro";
import { MapPin } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { DateChip } from "../../components/ui/DateChip";
import { RouteLink } from "../../components/ui/RouteLink";
import type { ApiPath } from "../../generated/api";
import { StructuredApiError, tenantPublicRequest } from "../../lib/api";
import { useChargesOn } from "../../lib/charges";
import { EventPrice } from "../events/EventPrice";
import type { PublicEventDetail } from "../events/eventTicketTypes";
import { eventActionLabel } from "../inventory/PublicEventCard";
import { MakerspaceSection } from "./MakerspaceSection";
import { deliveryLabel } from "../events/publicSurface";
import { isRetryable } from "../../lib/api/errors";
import { formatLocale, knownZone, otherZone } from "../../lib/format";

const PUBLIC_EVENTS_PATH: ApiPath = "/api/v1/public/{makerspace_slug}/events/";
export const FEATURED_LIMIT = 6;

/** Same endpoint and query key as the events page, so opening "All events" reuses this fetch. */
export function useFeaturedEvents(slug: string, enabled: boolean) {
  return useQuery({
    queryKey: ["public-events", slug],
    enabled: enabled && Boolean(slug),
    queryFn: () => tenantPublicRequest<PublicEventDetail[]>(slug,
      PUBLIC_EVENTS_PATH.replace("/api/v1", "").replace("{makerspace_slug}", encodeURIComponent(slug))),
    retry: (count, error) => !(error instanceof StructuredApiError && error.status < 500) && count < 2,
  });
}

/** An event shows in its own zone, else the space's (decision 2236), as on the events page (line-web-04a-r2 F5). */
export function eventZone(event: Pick<PublicEventDetail, "timezone_name">, timeZone?: string) {
  return knownZone(event.timezone_name) ?? knownZone(timeZone);
}

/** "17 Oct · 10:00 AM – 1:30 PM" in the event's zone, named when it is not the reader's; a multi-day event names both dates. */
export function eventWhen(event: PublicEventDetail, timeZone?: string) {
  const zone = eventZone(event, timeZone);
  // The reader's locale words the date and picks 12- or 24-hour time; the zone stays the event's.
  const day = new Intl.DateTimeFormat(formatLocale(), { day: "numeric", month: "short", timeZone: zone });
  const time = new Intl.DateTimeFormat(formatLocale(), { hour: "numeric", minute: "2-digit", timeZone: zone });
  const named = new Intl.DateTimeFormat(formatLocale(), { hour: "numeric", minute: "2-digit", timeZone: zone,
    timeZoneName: otherZone(zone) ? "short" : undefined });
  const start = new Date(event.starts_at);
  const end = new Date(event.ends_at);
  const sameDay = day.format(start) === day.format(end);
  return sameDay ? `${day.format(start)} · ${time.format(start)} – ${named.format(end)}`
    : `${day.format(start)} · ${time.format(start)} – ${day.format(end)} · ${named.format(end)}`;
}

function chips(event: PublicEventDetail) {
  // DY-73: how people attend leads the chips (absent while online events are off here).
  const labels = [deliveryLabel(event), event.category?.name, event.audience_label, ...(event.tags ?? [])]
    .filter((label): label is string => Boolean(label?.trim()));
  return [...new Set(labels.map((label) => label.trim()))].slice(0, 3);
}

function FeaturedEventCard({ event, href, timeZone, showPrice, ordersEnabled }: { event: PublicEventDetail; href: string; timeZone?: string; showPrice: boolean; ordersEnabled: boolean }) {
  const titleId = `featured-${event.public_token}`;
  return <li className="flex w-[85%] shrink-0 snap-start sm:w-80 md:w-auto">
    <article aria-labelledby={titleId} className="desk-panel flex w-full min-w-0 flex-col overflow-hidden">
      <div className="grid flex-1 content-start gap-3 p-5">
        <div className="flex min-w-0 items-start gap-3">
          <DateChip date={event.starts_at} seed={event.public_token} timeZone={eventZone(event, timeZone)} />
          <h3 id={titleId} className="min-w-0 flex-1 break-words">
            <RouteLink className="title-panel rounded-control hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" href={href}>{event.title}</RouteLink>
          </h3>
        </div>
        <p className="text-sm font-semibold text-ink"><time dateTime={event.starts_at}>{eventWhen(event, timeZone)}</time></p>
        {event.location ? <p className="flex min-w-0 items-start gap-1.5 text-sm text-muted">
          <MapPin aria-hidden="true" size={16} className="mt-0.5 shrink-0" /><span className="sr-only">{t`Venue: `}</span>
          <span className="line-clamp-2 [overflow-wrap:anywhere]">{event.location}</span>
        </p> : null}
        {chips(event).length ? <ul aria-label={t`Event tags`} className="flex flex-wrap gap-2">
          {chips(event).map((label) => <li key={label} className="rounded-full border border-line bg-surface px-3 py-1 text-xs font-semibold uppercase tracking-wide text-ink">{label}</li>)}
        </ul> : null}
        <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-2">
          {showPrice ? <EventPrice inline amount={event.payment_amount} currency={event.currency} tickets={event.ticket_types} ticketRequired={event.ticket_selection_required} /> : <span />}
          <RouteLink className={event.registration_open ? "desk-button-brand" : "desk-button"} href={href} aria-describedby={titleId}>{eventActionLabel(event, ordersEnabled)}</RouteLink>
        </div>
      </div>
      {/* Decorative: the title already names the event. The banner sits at the foot, as in the reference. */}
      {event.image_url ? <img src={event.image_url} alt="" loading="lazy" className="aspect-[2/1] w-full border-t border-line object-cover" /> : null}
    </article>
  </li>;
}

/** `ordersEnabled`: the space sells ticket orders, so a full orderable event reads "Sold out" (decision 2141). */
type Props = { slug: string; path: (part?: string) => string; timeZone?: string; ordersEnabled?: boolean };

/**
 * Upcoming public events as a rail: swipeable on phones, a grid from tablet up. The section is
 * absent, not empty, while loading and when nothing is coming up, so the page never shows a
 * placeholder heading over nothing. The endpoint already returns only public, published, not-yet-ended events.
 */
export function FeaturedActivities({ slug, path, timeZone, ordersEnabled = false }: Props) {
  const events = useFeaturedEvents(slug, true);
  const showPrice = useChargesOn("events", slug); // #184
  if (events.isLoading) return null;
  if (events.isError) return <MakerspaceSection id="featured" title={t`Featured activities`}>
    <p role="alert" className="flex flex-wrap items-center gap-3 text-sm text-muted">{isRetryable(events.error) ? t`Couldn't load upcoming events.` : (events.error instanceof Error ? events.error.message : t`This content is no longer available for your access.`)}{isRetryable(events.error) ? <button type="button" className="desk-button" onClick={() => void events.refetch()}>{t`Try again`}</button> : null}</p>
  </MakerspaceSection>;
  const now = Date.now();
  const upcoming = (events.data ?? []).filter((event) => Date.parse(event.ends_at) > now)
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at)).slice(0, FEATURED_LIMIT);
  if (!upcoming.length) return null;
  return <MakerspaceSection id="featured" title={t`Featured activities`} more={{ label: t`All events`, href: path("events") }}>
    <ul aria-label={t`Upcoming events`} className="relative flex snap-x snap-mandatory gap-4 overflow-x-auto pb-2 max-sm:-mx-4 max-sm:scroll-px-4 max-sm:px-4 md:grid md:grid-cols-[repeat(auto-fill,minmax(min(100%,17rem),1fr))] md:overflow-visible md:pb-0">
      {upcoming.map((event) => <FeaturedEventCard key={event.public_token} event={event} href={path(`events/${event.public_token}`)} timeZone={timeZone} showPrice={showPrice} ordersEnabled={ordersEnabled} />)}
    </ul>
  </MakerspaceSection>;
}
