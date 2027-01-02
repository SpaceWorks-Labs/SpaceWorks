import { ph, plural, t } from "@lingui/core/macro";
import { ListLayout } from "../../../components/layouts";
import { emailLogStatusLabel } from "../lifecycleLabels";
import { useState } from "react";
import { ConfirmDialog, ErrorBlock, ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { mayHaveArrived, notConfirmedLabel, notConfirmedText } from "../../notifications/notConfirmed";
import { deliveryReason } from "../../notifications/deliveryReasons";
import { useUrlListState } from "../../../lib/useUrlListState";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useStaffGet, type Makerspace } from "./shared";
import { staffRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import type { EmailLog } from "../../../generated/api";
type EmailLogStatus = "" | "sent" | "failed" | "pending" | "sending" | "skipped";
type EmailLogEntry = {
  id: number;
  to_email: string;
  subject: string;
  stream: string;
  event: string;
  audience: string;
  status: Exclude<EmailLogStatus, "">;
  error: string;
  attempts: number;
  created_at: string;
  sent_at: string | null;
} & Pick<EmailLog, "can_retry">;
type EmailLogResponse = {
  count: number;
  next: string | null;
  previous: string | null;
  results: EmailLogEntry[];
};

export function EmailLogPanel({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const list = useUrlListState({ status: "", recent_days: "", page: "1" });
  const status = list.values.status as EmailLogStatus;
  const page = list.page;
  const setPage = list.setPage;
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (list.values.recent_days) params.set("recent_days", list.values.recent_days);
  params.set("page", String(page));
  const query = params.toString();
  const logs = useStaffGet<EmailLogResponse>(
    ["email-logs", makerspace.id, query],
    `/admin/makerspace/${makerspace.id}/email-logs?${query}`,
  );
  const retry = useMutation({
    mutationFn: (id: number) =>
      staffRequest<EmailLogEntry>(`/admin/makerspace/${makerspace.id}/email-logs/${id}/retry`, {
        method: "POST",
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["email-logs", makerspace.id] });
    },
  });
  const [asking, setAsking] = useState<number | null>(null);
  const updateStatus = (value: EmailLogStatus) => {
    list.setFilter("status", value);
  };
  return <><ListLayout header={{ title: t`Delivery log`, subtitle: t`See what reached people and retry deliveries that need attention.` }}
    state={{ status: logs.isLoading ? "loading" : logs.error ? "error" : "ready", error: isRetryable(logs.error) ? (t`Couldn't load email logs. Try again.`) : (logs.error instanceof Error ? logs.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(logs.error) ? () => { void logs.refetch(); } : undefined }}
    isEmpty={logs.data?.results.length === 0} filtered={Boolean(status || list.values.recent_days)}
    empty={{ message: t`No email logs yet. Sent emails will appear here.` }}
    filteredEmpty={{ message: t`No email logs match. Try another status or date range.` }}
    filters={{ controls: <div className="grid gap-3">
      {list.values.recent_days ? <button className="desk-button" onClick={() => list.setFilter("recent_days", "")}>{plural(ph({ recentDays: Number(list.values.recent_days) || 0 }), { one: "Show all dates (currently the last day)", other: "Show all dates (currently the last # days)" })}</button> : null}
      <select aria-label={t`Delivery log status`} className="desk-input w-full" value={status} onChange={event => updateStatus(event.target.value as EmailLogStatus)}>
        <option value="">{t`All`}</option>{["sent", "failed", "pending", "sending", "skipped"].map(value => <option key={value} value={value}>{emailLogStatusLabel(value)}</option>)}
      </select></div> }}
    body={{ kind: "rows", rows: <>{retry.error ? <ErrorBlock error={retry.error} /> : null}{logs.data?.results.map(log => <ListRow key={log.id}
      title={log.subject || log.event || t`Email`} identity={{ kind: "date", date: log.created_at }}
      meta={<span className="grid gap-1"><span className="[overflow-wrap:anywhere]">{log.to_email} · {log.event || t`Email`} · {log.stream || t`General`}</span>
        <RelativeTime date={log.created_at} />{log.status === "failed" || log.status === "skipped" ? <span className="[overflow-wrap:anywhere]">{mayHaveArrived(log) ? notConfirmedText(log.error) : truncate(deliveryReason(log.error, log.can_retry))}</span> : null}</span>}
      right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={mayHaveArrived(log) ? notConfirmedLabel() : emailLogStatusLabel(log.status)} tone={mayHaveArrived(log) ? "warn" : log.status === "failed" ? "danger" : log.status === "sent" ? "success" : "neutral"} />
        {log.can_retry && !(retry.variables === log.id && retry.error && !isRetryable(retry.error))
          ? <button className="desk-button" disabled={retry.isPending} onClick={() => mayHaveArrived(log) || log.status === "sending" ? setAsking(log.id) : retry.mutate(log.id)}>{t`Retry`}</button> : null}</div>} />)}</> }}
    pagination={{ page, pageSize: 24, count: logs.data?.count ?? 0, onChange: setPage, query: logs, onGone: list.replacePage }} />
    <ConfirmDialog open={asking !== null} title={t({ id: "delivery.repeat.title", message: "Send this message again?" })} message={notConfirmedText()}
      confirmLabel={t({ id: "delivery.repeat.confirm", message: "Send again" })} onCancel={() => setAsking(null)}
      onConfirm={() => { if (asking !== null) retry.mutate(asking); setAsking(null); }} /></>;
}

function truncate(value: string) { return value.length > 140 ? `${value.slice(0, 137)}…` : value; }
