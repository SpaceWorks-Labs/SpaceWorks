import { t } from "@lingui/core/macro";
import { useState } from "react";
import { ConfirmDialog } from "../../../../components/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../../lib/api";
import { OwnerScoped, type FeedScope } from "../../../members/calendarFeeds/ownerScope";

export function MaintenanceFeedControl({ makerspaceId }: { makerspaceId: number }) {
  return <OwnerScoped>{scope => <FeedControl makerspaceId={makerspaceId} scope={scope} />}</OwnerScoped>;
}

function FeedControl({ makerspaceId, scope }: { makerspaceId: number; scope: FeedScope }) {
  const [url, setUrl] = useState("");
  const [action, setAction] = useState<"POST" | "DELETE" | null>(null);
  const client = useQueryClient();
  const path = `/admin/makerspaces/${makerspaceId}/maintenance/feed`;
  const key = ["maintenance-feed", makerspaceId, ...scope.key];
  const state = useQuery({ queryKey: key, queryFn: () => staffRequest<{ enabled: boolean }>(path, {}, scope.key[0]) });
  const feed = useMutation({
    mutationFn: (method: "POST" | "DELETE") => staffRequest<{ feed_url?: string } | undefined>(path,
      { method, ...(method === "POST" ? { body: JSON.stringify({}) } : {}) }, scope.key[0]),
    onSuccess: (result, method) => {
      if (!scope.admitted()) return;
      setUrl(result?.feed_url ?? "");
      setAction(null);
      client.setQueryData(key, { enabled: method === "POST" });
      void client.invalidateQueries({ queryKey: key });
    },
  });
  return <section className="grid gap-2 rounded border border-line p-3">
    <h3 className="title-section">{t`Maintenance calendar`}</h3>
    <p className="text-sm text-muted">{t`This private URL shows machines you can access. Keep it private; rotating invalidates the old URL. Usage-only schedules have no calendar date.`}</p>
    {state.isSuccess ? <div className="flex flex-wrap gap-2">
      <button className="desk-button" type="button" disabled={feed.isPending || state.isFetching}
        onClick={() => { feed.reset(); if (state.data.enabled) setAction("POST"); else feed.mutate("POST"); }}>
        {state.data.enabled ? t`Rotate calendar link` : t`Create calendar link`}
      </button>
      {state.data.enabled ? <button className="desk-button-ghost" type="button" disabled={feed.isPending || state.isFetching}
        onClick={() => { feed.reset(); setAction("DELETE"); }}>{t`Revoke calendar link`}</button> : null}
    </div> : null}
    {action ? <ConfirmDialog open tone="danger" safePrimary
      title={action === "POST" ? t`Rotate calendar link?` : t`Revoke calendar link?`}
      message={t`Existing subscriptions will stop updating.`}
      confirmLabel={action === "POST" ? t`Rotate link` : t`Revoke link`} pending={feed.isPending} error={feed.error}
      onCancel={() => setAction(null)} onConfirm={() => feed.mutate(action)} /> : null}
    {state.error ? <p role="alert" className="text-sm text-danger">{state.error.message}</p> : null}
    {url ? <input className="desk-input" aria-label={t`Private maintenance calendar URL`} readOnly value={url} onFocus={event => event.target.select()} /> : null}
    {feed.error && !action ? <p role="alert" className="text-sm text-danger">{feed.error.message}</p> : null}
  </section>;
}
