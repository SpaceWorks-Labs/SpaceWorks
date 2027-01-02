import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ActionControl, ErrorBlock } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { staffRequest } from "../../lib/api";
import { eventErrorText } from "./eventUi";
import { eventSeriesKeys } from "./eventSeriesApi";
import { eventKeys } from "./eventsApi";
import { organizedEventKeys } from "./organizedEventsApi";

const statusLabel = (status: string) => ({ invited: t`Invited — waiting for them to accept`, accepted: t`Accepted`, declined: t`Declined` } as Record<string, string>)[status] ?? status;

type Collaborator = {
  id: number; makerspace_name: string; makerspace_slug: string; status: string;
};

export function EventSeriesCollaborators({ visible = true,  seriesId, makerspaceId }: { visible?: boolean;  seriesId: number; makerspaceId: number }) {
  const client = useQueryClient();
  const [slug, setSlug] = useState("");
  const path = `/admin/event-series/${seriesId}/collaborators/`;
  const query = useQuery({
    queryKey: eventSeriesKeys.collaborators(seriesId),
    queryFn: () => staffRequest<Collaborator[]>(path),
  });
  const invalidate = () => Promise.all([
    client.invalidateQueries({ queryKey: eventSeriesKeys.collaborators(seriesId) }),
    client.invalidateQueries({ queryKey: eventSeriesKeys.occurrences(seriesId) }),
    client.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
    client.invalidateQueries({ queryKey: organizedEventKeys.all }),
    client.invalidateQueries({ queryKey: ["member"] }),
  ]);
  const replace = useMutation({
    // screens-01a F1: the PUT replaces the whole set; `expected_slugs` lets the server refuse a list that is not current.
    mutationFn: (input: { slugs: string[]; expected_slugs: string[] }) => staffRequest<Collaborator[]>(path, {
      method: "PUT", body: JSON.stringify(input),
    }), onSuccess: invalidate,
    onError: (error) => {
      if ((error as { status?: number }).status === 409) void client.invalidateQueries({ queryKey: eventSeriesKeys.collaborators(seriesId) });
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => staffRequest<void>(`/admin/event-series-collaborations/${id}/remove/`, { method: "POST" }),
    onSuccess: invalidate,
  });
  const rows = query.data ?? [];
  const invite = () => {
    if (!query.isSuccess) return;
    const current = rows.map((row) => row.makerspace_slug);
    replace.mutate({ slugs: Array.from(new Set([...current, slug.trim().toLowerCase()])), expected_slugs: current }, { onSuccess: () => setSlug("") });
  };
  if (!visible) return null;
  return <section aria-labelledby="series-collaborators-title">
    <h3 id="series-collaborators-title" className="title-section">{t`Series partners`}</h3>
    <p className="mt-1 text-sm text-muted">{t`One accepted invitation applies to every current and future occurrence.`}</p>
    {query.isPending ? <LogoLoader label={t`Loading partners…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock className="mt-3" error={query.error} resource={t`the series partners`} onRetry={() => { void query.refetch(); }} />
    {query.isSuccess && !rows.length ? <p className="mt-3 text-sm text-muted">{t`No partner makerspaces yet.`}</p> : null}
    <ul className="mt-3 space-y-2 text-sm">{rows.map((row) => <li key={row.id} className="flex flex-wrap items-center justify-between gap-2"><span className="min-w-0 break-words">{row.makerspace_name} ({row.makerspace_slug}) · {statusLabel(row.status)}</span><ActionControl action={{ label: t`Remove`, tone: "danger", disabled: remove.isPending,
      confirm: { title: t`Remove ${ph({ makerspaceName: row.makerspace_name })}?`, message: t`They stop co-hosting every occurrence of this series. Invite them again to undo this.`, confirmLabel: t`Remove partner` },
      onClick: () => remove.mutate(row.id) }} /></li>)}</ul>
    <div className="mt-3 flex flex-wrap items-end gap-2"><label className="grid gap-1 text-sm font-semibold text-ink">{t`Makerspace slug`}<input className="desk-input" value={slug} onChange={(e) => setSlug(e.target.value)} /></label><button className="desk-button" type="button" disabled={!slug.trim() || replace.isPending || !query.isSuccess} onClick={invite}>{t`Invite`}</button></div>
    {replace.error || remove.error ? <p className="mt-2 text-sm text-danger" role="alert">{eventErrorText(remove.error ?? replace.error)}</p> : null}
  </section>;
}
