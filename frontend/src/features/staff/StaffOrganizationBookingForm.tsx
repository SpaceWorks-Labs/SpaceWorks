import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContext, useState, type FormEvent } from "react";
import { knownZone, wallTimeToIso } from "../../lib/format";
import { StaffListContext } from "./StaffListContext";

import { invalidatePaymentViews } from "./paymentsApi";
import { organizationHoursKeys } from "./organizationHoursApi";
import { staffRequest } from "../../lib/api";
import { bookingKeys, type BookableSpace, type Booking } from "./bookingsApi";
import { StaffBookingAvailability } from "./StaffBookingAvailability";
import { OrganizationHoursBankEditor } from "./OrganizationHoursBankEditor";
import { LogoLoader } from "../../components/LogoLoader";
import { ActionControl, ErrorBlock } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

type OrganizationChoice = { organization_id: number; name: string; contacts: { member_id: number; name: string }[] };

/**
 * Decision 223 P2 (`bookings.organization_bookings`): staff book a space for an organization's
 * partner event. The booking is made for one of the organization's members at this space (the
 * contact the room charge is recorded against) and shows the organization's name.
 */
export function StaffOrganizationBookingForm({ makerspaceId, space }: { makerspaceId: number; space: BookableSpace }) {
  const client = useQueryClient();
  const choices = useQuery({ queryKey: ["booking-space", space.id, "organization-choices"], retry: false,
    queryFn: () => staffRequest<OrganizationChoice[]>(`/admin/spaces/${space.id}/organization-bookings/choices/`) });
  const [organizationId, setOrganizationId] = useState(0);
  const [contactId, setContactId] = useState(0);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [note, setNote] = useState("");
  useUnsavedWork(Boolean(organizationId || start || end || note));
  const create = useMutation({
    mutationFn: (body: { organization_id: number; contact_member_id: number; starts_at: string; ends_at: string; note: string }) =>
      staffRequest<Booking>(`/admin/spaces/${space.id}/organization-bookings/`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: async () => {
      invalidatePaymentViews(client, makerspaceId);
      setOrganizationId(0); setContactId(0); setNote("");
      // The same times would now clash with this very booking (screens-01b-r2 F5).
      setStart(""); setEnd("");
      await Promise.all([
        client.invalidateQueries({ queryKey: bookingKeys.bookings(space.id) }),
        client.invalidateQueries({ queryKey: bookingKeys.availability(space.id) }),
        client.invalidateQueries({ queryKey: bookingKeys.spaces(makerspaceId) }),
        client.invalidateQueries({ queryKey: ["booking-queue", makerspaceId] }),
        client.invalidateQueries({ queryKey: organizationHoursKeys.all }),
        client.invalidateQueries({ queryKey: ["public-space-availability"] }),
      ]);
    },
  });
  const organization = choices.data?.find(row => row.organization_id === organizationId);
  // Typed on the space's clock, whatever the browser's zone (decision 2306).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const startsAt = wallTimeToIso(start, spaceZone) ?? "";
  const endsAt = wallTimeToIso(end, spaceZone) ?? "";
  const ready = Boolean(organizationId && contactId && startsAt && endsAt && endsAt > startsAt);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready) create.mutate({ organization_id: organizationId, contact_member_id: contactId, starts_at: startsAt, ends_at: endsAt, note: note.trim() });
  };
  // The hours editor has forms of its own, so it stays outside this one: a nested submit would also book (screens-01b F3).
  return <div className="mb-4 grid gap-3 rounded-lg border border-line p-3">
  <form className="grid gap-3" onSubmit={submit}>
    <h4 className="title-section">{t`Book for an organization`}</h4>
    <p className="text-xs text-muted">{t`For a partner organization's event. The room charge, if any, is recorded against the contact you choose.`}</p>
    {choices.isPending ? <LogoLoader label={t`Loading organizations…`} size={48} className="min-h-16 py-3" /> : null}
    {choices.isError && isRetryable(choices.error) ? <ErrorBlock error={choices.error} resource={t`organizations`} onRetry={() => { void choices.refetch(); }} />
      : choices.isError ? <p role="alert" className="text-sm text-danger">{t`Organizations are unavailable. Check that organization bookings are switched on.`}</p> : null}
    {choices.isSuccess && !choices.data.length ? <p className="text-sm">{t`No organization is linked to this space yet.`}</p> : null}
    {choices.data?.length ? <fieldset className="grid gap-3 sm:grid-cols-2" disabled={create.isPending}>
      <label className="grid gap-1 text-sm">{t`Organization`}
        <select className="desk-input" required value={organizationId} onChange={change => { setOrganizationId(Number(change.target.value)); setContactId(0); }}>
          <option value={0}>{t`Select an organization`}</option>
          {choices.data.map(row => <option key={row.organization_id} value={row.organization_id}>{row.name}</option>)}
        </select></label>
      <label className="grid gap-1 text-sm">{t`Contact`}
        <select className="desk-input" required value={contactId} disabled={!organization} onChange={change => setContactId(Number(change.target.value))}>
          <option value={0}>{organization && !organization.contacts.length ? t`No member of this organization belongs to the space` : t`Select a contact`}</option>
          {organization?.contacts.map(row => <option key={row.member_id} value={row.member_id}>{row.name}</option>)}
        </select></label>
      <label className="grid gap-1 text-sm">{spaceZone ? t`Starts (space time, ${ph({ spaceZone })})` : t`Starts (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required value={start} onChange={change => setStart(change.target.value)} /></label>
      <label className="grid gap-1 text-sm">{spaceZone ? t`Ends (space time, ${ph({ spaceZone })})` : t`Ends (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required value={end} onChange={change => setEnd(change.target.value)} /></label>
      <label className="grid gap-1 text-sm sm:col-span-2">{t`Staff note`}<textarea className="desk-input" maxLength={5000} value={note} onChange={change => setNote(change.target.value)} /></label>
    </fieldset> : null}
    <StaffBookingAvailability spaceId={space.id} start={start} end={end} refresh={create.isSuccess ? create.submittedAt : 0} />
    {create.error ? <p role="alert" className="text-sm text-danger">{create.error.message}</p> : null}
    {create.isSuccess ? <LiveStatus className="text-sm text-success-ink">{create.data.status === "pending" ? t`Booking requested; it awaits approval.` : t`Booking created.`}</LiveStatus> : null}
    <ActionControl submit primary className="w-full sm:w-fit" action={{ label: t`Create organization booking`, disabled: !ready,
      disabledReason: t`Choose an organization, a contact, and an end time after the start.`, pending: create.isPending, pendingLabel: t`Booking…` }} />
  </form>
  {organizationId ? <OrganizationHoursBankEditor key={organizationId} makerspaceId={makerspaceId} organizationId={organizationId} /> : null}
  </div>;
}
