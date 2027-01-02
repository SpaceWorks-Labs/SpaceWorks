import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { staffRequest } from "../../../lib/api";
import { formatEventDateTime } from "../../events/formatEventDateTime";
import { opsStatusLabel } from "../opsPresentation";
import type { Domain } from "./api";
import { EventPanelPager } from "../EventPanelPager";
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorBlock } from "../../../components/ui/ErrorBlock";
import { useStepBackPage } from "../../../lib/useStepBackPage";

type Choice = { id: number; title?: string; name?: string; space_name?: string; starts_at?: string; timezone_name?: string };
type Page = { count?: number; results: Choice[]; next: string | null; previous: string | null };
/** A choice as the desk knows it: the event's title or the booked space, with the time it starts. */
export function choiceName(row: Choice, domain: Domain, spaceName?: string) {
  const name = domain === "event" ? row.title || t`Event #${ph({ id: row.id })}` : spaceName || row.space_name || t`Booking #${ph({ id: row.id })}`;
  return row.starts_at ? `${name} · ${formatEventDateTime(row.starts_at, row.timezone_name)}` : name;
}

function EventChoices({ tenant, scope, onSelect }: { tenant: number; scope: string; onSelect: (id: number, name: string) => void }) {
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: ["loan-context-choices", scope, "event", page],
    queryFn: () => staffRequest<Page>(`/admin/accessible-events/?page=${page}&makerspace_id=${tenant}`), retry: false });
  useStepBackPage(list, page, setPage);
  return <div className="grid gap-2">{list.isPending ? <LogoLoader label={t`Loading choices…`} size={48} className="min-h-16 py-3" /> : list.isError ? <ErrorBlock error={list.error} resource={t`events`} onRetry={() => { void list.refetch(); }} /> : <>
    {!list.data.results.length ? <p>{t`No choices are available.`}</p> : null}
    <ul className="grid gap-2">{list.data.results.filter(row => Number.isSafeInteger(row.id) && row.id > 0).map(row => <li key={row.id}>
      <button type="button" className="desk-button" onClick={() => onSelect(row.id, choiceName(row, "event"))}>{choiceName(row, "event")}</button>
    </li>)}</ul><Pager previous={list.data.previous} next={list.data.next} count={list.data.count} page={page} setPage={setPage} />
  </>}</div>;
}

function Pager({ previous, next, count, page, setPage }: { previous: string | null; next: string | null; count?: number; page: number; setPage: (page: number) => void }) {
  return <EventPanelPager page={page} setPage={setPage} count={count} previous={previous} next={next} />;
}

function BookingChoices({ tenant, scope, onSelect }: { tenant: number; scope: string; onSelect: (id: number, name: string) => void }) {
  const [space, setSpace] = useState<number | undefined>();
  const [spacePage, setSpacePage] = useState(1);
  const [bookingPage, setBookingPage] = useState(1);
  const spaces = useQuery({ queryKey: ["loan-context-choices", scope, "booking-spaces", spacePage],
    queryFn: () => staffRequest<Page>(`/admin/makerspaces/${tenant}/spaces/?page=${spacePage}`), retry: false });
  useStepBackPage(spaces, spacePage, setSpacePage);
  const bookings = useQuery({ queryKey: ["loan-context-choices", scope, "booking-rows", space, bookingPage],
    queryFn: () => staffRequest<Page>(`/admin/spaces/${space}/bookings/?page=${bookingPage}&ordering=starts_at`),
    enabled: Boolean(space), retry: false });
  useStepBackPage(bookings, bookingPage, setBookingPage);
  const spaceName = spaces.data?.results.find(row => row.id === space)?.name;
  return <div className="grid gap-2">
    <p>{t`Choose a space, then the specific booking.`}</p>
    {spaces.isPending ? <LogoLoader label={t`Loading spaces…`} size={48} className="min-h-16 py-3" /> : spaces.isError ? <ErrorBlock error={spaces.error} resource={t`bookable spaces`} onRetry={() => { void spaces.refetch(); }} /> : <>
      {!spaces.data.results.length ? <p>{t`No spaces are available.`}</p> : null}
      <ul className="grid gap-2">{spaces.data.results.filter(row => Number.isSafeInteger(row.id) && row.id > 0).map(row => <li key={row.id}>
        <button type="button" className="desk-button" aria-pressed={space === row.id} onClick={() => { setSpace(row.id); setBookingPage(1); }}>{row.name || t`Space #${ph({ id: row.id })}`}</button>
      </li>)}</ul><Pager previous={spaces.data.previous} next={spaces.data.next} count={spaces.data.count} page={spacePage} setPage={setSpacePage} />
    </>}
    {space ? bookings.isPending ? <LogoLoader label={t`Loading bookings…`} size={48} className="min-h-16 py-3" /> : bookings.isError ? <ErrorBlock error={bookings.error} resource={t`bookings`} onRetry={() => { void bookings.refetch(); }} /> : <>
      {!bookings.data.results.length ? <p>{t`No bookings are available.`}</p> : null}
      <ul className="grid gap-2">{bookings.data.results.filter(row => Number.isSafeInteger(row.id) && row.id > 0).map(row => <li key={row.id}>
        <button type="button" className="desk-button" onClick={() => onSelect(row.id, choiceName(row, "booking", spaceName))}>{choiceName(row, "booking", spaceName)}</button>
      </li>)}</ul><Pager previous={bookings.data.previous} next={bookings.data.next} count={bookings.data.count} page={bookingPage} setPage={setBookingPage} />
    </> : null}
  </div>;
}

export function Choices({ tenant, domain, scope, onSelect }: { tenant: number; domain: Domain; scope: string; onSelect: (id: number, name: string) => void }) {
  return domain === "event" ? <EventChoices tenant={tenant} scope={scope} onSelect={onSelect} /> : <BookingChoices tenant={tenant} scope={scope} onSelect={onSelect} />;
}

type Registration = { id: number; name?: string; status?: string };
export function Participants({ eventId, scope, value, onChange }: { eventId: number; scope: string; value: number | null | undefined; onChange: (id: number | null) => void }) {
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: ["loan-context-participants", scope, eventId, page],
    queryFn: () => staffRequest<{ count?: number; results: Registration[]; next: string | null; previous: string | null }>(`/admin/events/${eventId}/registrations/?page=${page}`), retry: false });
  return <fieldset className="grid gap-2"><legend>{t`Event participant`}</legend>
    <p className="text-sm text-muted">{t`The participant is context and does not change the borrower.`}</p>
    <button type="button" className="desk-button" aria-pressed={value === null} onClick={() => onChange(null)}>{t`No participant`}</button>
    {list.isPending ? <LogoLoader label={t`Loading participants…`} size={48} className="min-h-16 py-3" /> : list.isError ? <ErrorBlock error={list.error} resource={t`participants`} onRetry={() => { void list.refetch(); }} /> : <>
      <ul className="grid gap-2">{list.data.results.filter(row => Number.isSafeInteger(row.id) && row.id > 0).map(row => <li key={row.id}>
        <button type="button" className="desk-button" aria-pressed={value === row.id} onClick={() => onChange(row.id)}>{row.name || t`Participant #${ph({ id: row.id })}`}{row.status ? ` · ${opsStatusLabel(row.status)}` : ""}</button>
      </li>)}</ul><EventPanelPager page={page} setPage={setPage} count={list.data.count} next={list.data.next} />
    </>}
  </fieldset>;
}
