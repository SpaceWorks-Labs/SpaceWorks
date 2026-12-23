import { t } from "@lingui/core/macro";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ErrorText } from "../../components/ui";
import { formatLocale, localDateIn, wallTimeToIso } from "../../lib/format";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";

/** One `unavailable` row of the staff availability read (`busy_overlay`). Hand-typed until regeneration. */
export type StaffBusyBlock = {
  starts_at: string; ends_at: string;
  kind: "room_outage" | "machine_repair" | "closed";
  severity: "block" | "warn";
  reason: string;
};

const DAYS = 14; // the staff availability read answers at most 14 days at a time

function kindLabel(block: StaffBusyBlock) {
  if (block.kind === "machine_repair") return t`Machine under repair`;
  return block.severity === "warn" ? t`Room out of service (bookings still allowed)` : t`Room out of service`;
}

/** P5-F4: the two-week window starts at midnight on the space's clock (the browser's until the space's zone is known). */
export function spaceWindow(timeZone: string | undefined, now: Date = new Date()) {
  const [y, m, d] = localDateIn(timeZone, now).split("-").map(Number);
  const day = (offset: number) => new Date(Date.UTC(y, m - 1, d + offset)).toISOString().slice(0, 10);
  return { starts_at: wallTimeToIso(`${day(0)}T00:00`, timeZone)!, ends_at: wallTimeToIso(`${day(DAYS - 1)}T00:00`, timeZone)! };
}

const noAccess = (error: unknown) => error instanceof StructuredApiError && [401, 403, 404].includes(error.status);

/** Room outages and machine repair over the next two weeks, beside the staff schedule.
 * Closed hours are left out: every night would be listed, and admission already refuses them. */
export function BookingUnavailableBlocks({ spaceId }: { spaceId: number }) {
  const [zone, setZone] = useState<string | undefined>(undefined);
  const window = useMemo(() => spaceWindow(zone), [zone]);
  const query = useQuery({
    queryKey: ["staff-booking-unavailable", spaceId, window.starts_at],
    queryFn: () => staffRequest<{ unavailable?: StaffBusyBlock[]; timezone: string }>(
      `/admin/spaces/${spaceId}/bookings/availability/?` + new URLSearchParams(window)),
    retry: false,
    // Moving the window onto the space's clock keeps this space's rows on screen; another space never borrows them.
    placeholderData: (previous, previousQuery) => previousQuery?.queryKey[1] === spaceId ? previous : undefined,
  });
  const reportedZone = query.data?.timezone;
  useEffect(() => { if (reportedZone) setZone(reportedZone); }, [reportedZone]);
  // A failed read is said out loud: an empty list would read as "no outages". No access shows nothing.
  if (query.isError && !noAccess(query.error)) return <ErrorText message={t`Unavailable times could not be loaded.`} onRetry={() => void query.refetch()} />;
  const blocks = (query.data?.unavailable ?? []).filter(block => block.kind !== "closed");
  if (!blocks.length) return null;
  const format = new Intl.DateTimeFormat(formatLocale(), { dateStyle: "medium", timeStyle: "short", timeZone: query.data?.timezone });
  return <section aria-label={t`Unavailable times`} className="grid gap-2">
    <h3 className="eyebrow">{t`Unavailable in the next two weeks`}</h3>
    <ul className="grid gap-2">{blocks.map(block => <li key={block.kind + block.starts_at}
      className="break-words rounded-lg border border-warn bg-warn-soft px-3 py-2 text-sm text-ink">
      <span className="mr-2 font-semibold">{kindLabel(block)}</span>
      <time className="tabular-nums" dateTime={block.starts_at}>{format.format(new Date(block.starts_at))} – {format.format(new Date(block.ends_at))}</time>
      {block.reason ? <span className="ml-2 text-muted">{block.reason}</span> : null}
    </li>)}</ul>
  </section>;
}
