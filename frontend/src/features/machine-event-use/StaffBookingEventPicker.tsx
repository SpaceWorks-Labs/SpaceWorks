import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../components/LogoLoader";
import { ErrorText, Field } from "../../components/ui";
import { isRetryable, isSurfaceOff } from "../../lib/api/errors";
import { eventUseKeys, fetchStaffEventOptions } from "./api";

/**
 * "This is for an event" on the staff booking form for a machine space (decision 342). Staff with machine
 * authority may pick any open event of the space; the server holds everyone else to the member's own events.
 * The select appears when the space has open events visible to the staff member.
 */
export function StaffBookingEventPicker({ makerspaceId, value, onChange, disabled }: {
  makerspaceId: number; value: string; onChange: (eventId: string) => void; disabled?: boolean;
}) {
  const events = useQuery({ queryKey: eventUseKeys.staffOptions(makerspaceId), queryFn: () => fetchStaffEventOptions(makerspaceId),
    retry: false, staleTime: 60_000 });
  if (events.isError) return isSurfaceOff(events.error) ? null : <div className="sm:col-span-2">
    <ErrorText message={t`Couldn't load events.`}
      onRetry={isRetryable(events.error) && !events.isFetching ? () => { void events.refetch(); } : undefined} />
  </div>;
  if (events.isLoading) return <LogoLoader label={t`Loading events…`} size={32} className="min-h-11 sm:col-span-2" />;
  if (!events.data?.length) return null;
  return <Field label={t`This is for an event`} hint={t`Optional. Logged with the booking for the event's organisers.`} className="sm:col-span-2">
    <select className="desk-input min-h-11 w-full" value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
      <option value="">{t`Not for an event`}</option>
      {events.data.map(row => <option key={row.id} value={String(row.id)}>{row.title}</option>)}
    </select>
  </Field>;
}
