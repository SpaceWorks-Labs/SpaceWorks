import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { groupingsApi } from "../staff/groupings/groupingsApi";

/**
 * The grouping values the space holds for the signed-in member, read-only (decision 960). Only dimensions the space
 * asks on its join form are listed; ones kept for staff stay private. Renders nothing while the space has no
 * groupings on, the member holds none, or the server refuses.
 */
export function MyGroupings({ makerspaceId }: { makerspaceId: number }) {
  const rows = useQuery({ queryKey: ["member", makerspaceId, "my-groupings"], queryFn: () => groupingsApi.myGroupings(makerspaceId), retry: false });
  if (!rows.data?.length) return null;
  return <section aria-label={t`Your groups`} className="grid gap-1">
    <h3 className="title-section">{t`Your groups`}</h3>
    <dl className="grid gap-1 text-sm">{rows.data.map(row => <div key={row.dimension_id} className="flex flex-wrap gap-2">
      <dt className="text-muted">{row.dimension}</dt><dd className="font-semibold text-ink">{row.value}</dd></div>)}</dl>
    <p className="text-sm text-muted">{t`Ask a staff member if one of these needs changing.`}</p>
  </section>;
}
