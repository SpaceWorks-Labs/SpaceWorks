import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../../../components/LogoLoader";
import { ErrorText } from "../../../../components/ui";
import { RouteLink } from "../../../../components/ui/RouteLink";
import { staffRequest } from "../../../../lib/api";
import { isRetryable, isSurfaceOff, StructuredApiError } from "../../../../lib/api/errors";
import { formatDateTime } from "../../../../lib/format";
import { useCrossLink } from "../../crossLinks/staffHref";

type Upcoming = { link_id: number; event_id: number; title: string; starts_at: string; certification_type: number;
  certification_type_name: string; machine_type_id: number };

/**
 * Decision 259 (MC4): the upcoming induction events for this machine type, so a Machine Manager sees them
 * without the Events tab. The event page itself opens only for staff who may open Events; others see the list.
 * The section is optional and stays hidden when the certification API is retired.
 */
export function InductionEventsSection({ makerspaceId, machineTypeId }: { makerspaceId: number; machineTypeId: number }) {
  const link = useCrossLink();
  const rows = useQuery({ queryKey: ["induction-events", makerspaceId, machineTypeId], retry: false,
    queryFn: () => staffRequest<Upcoming[]>(`/admin/makerspaces/${makerspaceId}/induction-events?machine_type=${machineTypeId}`) });
  if (rows.isError) {
    if (isSurfaceOff(rows.error) || (rows.error instanceof StructuredApiError
      && rows.error.status === 410 && rows.error.code === "certifications_retired")) return null;
    return <ErrorText message={t`Couldn't load induction events.`}
      onRetry={isRetryable(rows.error) && !rows.isFetching ? () => { void rows.refetch(); } : undefined} />;
  }
  if (rows.isLoading) return <LogoLoader label={t`Loading induction events…`} size={32} className="min-h-11" />;
  if (!rows.data?.length) return null;
  return <section aria-label={t`Induction events`} className="grid gap-2 rounded-xl border border-line p-3">
    <h4 className="title-section">{t`Induction events`}</h4>
    <ul className="grid gap-1 text-sm">{rows.data.map(row => {
      const href = link("events", { event: row.event_id });
      const label = `${row.title} · ${formatDateTime(row.starts_at)} · ${row.certification_type_name}`;
      return <li key={row.link_id}>{href ? <RouteLink className="underline" href={href}>{label}</RouteLink> : label}</li>;
    })}</ul>
  </section>;
}
