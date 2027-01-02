import { ph, plural, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, ErrorBlock, RelativeTime } from "../../components/ui";
import { Pagination } from "../../components/ui/Pagination";
import { staffRequest } from "../../lib/api";
import { useStepBackPage } from "../../lib/useStepBackPage";

type Broadcast = { id: number; title: string; body: string; created_at: string; recipients: number | null };
type Page = { count: number; results: Broadcast[] };
const PAGE_SIZE = 24;

export function BroadcastHistory({ makerspaceId }: { makerspaceId: number }) {
  const [page, setPage] = useState(1);
  const history = useQuery({
    queryKey: ["broadcast-history", makerspaceId, page],
    queryFn: () => staffRequest<Page>(`/notifications/broadcasts/${makerspaceId}/history?page=${page}`),
    retry: false,
  });
  useStepBackPage(history, page, setPage);
  if (history.isLoading) return <LogoLoader label={t`Loading sent announcements…`} size={48} />;
  if (history.error) return <ErrorBlock error={history.error} onRetry={() => { void history.refetch(); }} />;
  if (!history.data?.count) return <EmptyState message={t`No announcements have been sent yet.`} />;
  return <div className="grid gap-4">
    <ul className="grid gap-3">{history.data.results.map(row => <li key={row.id} className="desk-panel grid gap-2 p-4">
      <h3 className="title-section break-words">{row.title}</h3>
      <p className="whitespace-pre-wrap break-words">{row.body}</p>
      <div className="flex flex-wrap gap-3 text-sm text-muted">
        <RelativeTime date={row.created_at} exact />
        {row.recipients !== null ? <span>{plural(ph({ recipients: row.recipients }), {
          one: "Queued for # eligible member", other: "Queued for # eligible members",
        })}</span> : null}
      </div>
    </li>)}</ul>
    <Pagination page={page} onChange={setPage} count={history.data.count} pageSize={PAGE_SIZE}
      totalPages={Math.ceil(history.data.count / PAGE_SIZE)} />
  </div>;
}
