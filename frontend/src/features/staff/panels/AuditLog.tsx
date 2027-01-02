import { formatDate, formatDateTime } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { ListLayout } from "../../../components/layouts";
import { DataTable, ErrorText, RelativeTime } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { useUrlListState } from "../../../lib/useUrlListState";
import { ListViewControls } from "../ListViewControls";
import { AuditLogFilters, auditFilterLabel, auditFilterParams, emptyAuditFilters, type AuditFilters } from "./AuditLogFilters";
import { AuditLogDetails } from "./AuditLogDetails";
import { auditAreaLabel, auditAreasFor } from "./auditAreas";
import { AuditVerificationStatus } from "./AuditVerificationStatus";
import { useStaffGet } from "./shared";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import type { AuditLog as ApiAuditLog } from "../../../generated/api";

type AuditLogEntry = {
  id: number; action: string; action_label: string; actor_display: string | null;
  target_type: string; target_id: string | number | null;
  meta: Record<string, unknown>; meta_redacted: boolean; created_at: string;
} & Pick<ApiAuditLog, "actor_not_carried">;
type AuditLogResponse = { count: number; next: string | null; previous: string | null; results: AuditLogEntry[] };

/** One space's trail, or with `platform` (#190) every space plus the platform's own rows, for the superadmin.
 * `actions` are the reader's effective actions in the space; without them (superadmin) the whole trail shows. */
export function AuditLog({ makerspaceId, platform = false, actions }: { makerspaceId?: number; platform?: boolean; actions?: readonly string[] }) {
  // #219e: a reader who is not the Space Manager sees only their own areas' rows (server-enforced).
  const areas = platform ? null : auditAreasFor(actions);
  const list = useUrlListState({ ...emptyAuditFilters, makerspace: makerspaceId ? String(makerspaceId) : "", platform_only: "", ordering: "-created_at", page: "1" });
  const filters: AuditFilters = list.values;
  const filterParams = auditFilterParams(filters);
  // Verification selects by the server's audit filters; `area` and `person` are list-only narrowings.
  const verifyParams = Object.fromEntries(Object.entries(filterParams).filter(([key]) => key !== "area" && key !== "person"));
  // A check covers every row of the space, so only a reader of the whole trail may start one. A manager
  // limited to one unit holds the same actions; only the server knows the limit, so ask it once.
  const wholeTrail = !platform && !areas && (!actions || actions.includes("view_audit"));
  const checks = useStaffGet(["audit-verification-access", filters.makerspace],
    `/admin/makerspace/${filters.makerspace}/audit-verifications`, wholeTrail && Boolean(actions && filters.makerspace));
  const canVerify = wholeTrail && !(checks.error instanceof StructuredApiError && checks.error.status === 403);
  const params = new URLSearchParams(filterParams);
  params.set("page", String(list.page));
  params.set("ordering", list.values.ordering);
  if (platform && list.values.platform_only) params.set("platform_only", "true");
  const query = params.toString();
  const spaceLogs = useStaffGet<AuditLogResponse>(["audit", query], `/admin/audit-logs?${query}`, !platform);
  const platformLogs = useQuery({ queryKey: ["platform-audit", query], enabled: platform,
    queryFn: () => staffRequest<AuditLogResponse>(`/admin/audit-logs?${query}`, {}, "platform") });
  const logs = platform ? platformLogs : spaceLogs;
  const clear = () => list.update({ ...emptyAuditFilters, makerspace: makerspaceId ? String(makerspaceId) : "", platform_only: "" });
  const chips = Object.entries(filters).filter(([key, value]) => key in emptyAuditFilters && value && !(key === "makerspace" && value === String(makerspaceId)))
    .map(([key, value]) => ({ key, label: key === "area" ? t`Area: ${ph({ auditAreaLabel: auditAreaLabel(value) })}` : `${auditFilterLabel(key)}: ${key === "start" || key === "end" ? formatDate(value) : value}`, onRemove: () => list.update({ [key]: "" }) }))
    .concat(platform && list.values.platform_only ? [{ key: "platform_only", label: t`Platform-level only`, onRemove: () => list.update({ platform_only: "" }) }] : []);

  return <>{checks.error && isRetryable(checks.error) ? <ErrorText resource={t`the audit checks`} onRetry={() => void checks.refetch()} /> : null}<ListLayout width="wide"
    header={{ title: platform ? t`Platform audit log` : t`Audit log`, subtitle: platform ? t`Every space's trail and the platform's own actions, append-only. Filter by makerspace ID, or show platform-level rows only.` : areas ? t`State changes in the areas you work in, append-only. The Space Manager sees the whole trail.` : t`Every state change in this makerspace, append-only.`, meta: canVerify ? <AuditVerificationStatus key={new URLSearchParams(verifyParams).toString()} makerspaceId={filters.makerspace} params={verifyParams} /> : undefined }}
    state={{ status: logs.isLoading ? "loading" : logs.error ? "error" : "ready", error: isRetryable(logs.error) ? (t`Couldn't load audit entries${ph({ errorMessage: logs.error?.message ? ` (${logs.error.message})` : "" })}. Try again.`) : (logs.error instanceof Error ? logs.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(logs.error) ? () => void logs.refetch() : undefined }}
    isEmpty={Boolean(logs.data && !logs.data.results.length)} filtered={chips.length > 0}
    empty={{ message: areas ? t`No audit entries in your areas yet.` : t`No audit entries yet. Complete a workflow to start the trail.` }}
    filteredEmpty={{ message: t`No entries match these filters. Clear filters to see the trail.`, action: { label: t`Clear filters`, onClick: clear } }}
    filters={{ sort: makerspaceId ? <ListViewControls state={list} makerspaceId={makerspaceId} entity="audit" search={false} sorts={[["-created_at", t`Newest`], ["created_at", t`Oldest`], ["action", t`Action`]]} /> : undefined,
      // Active filters stay visible (and removable) outside the closed popover.
      activeCount: chips.length, chips, controls: <>{platform ? <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={Boolean(list.values.platform_only)}
        onChange={event => list.update({ platform_only: event.target.checked ? "1" : "" })} />{t`Platform-level rows only`}</label> : null}
        <AuditLogFilters filters={filters} areas={areas} showMakerspace={platform || !makerspaceId} onChange={next => list.update(next)} /></>, onClear: clear }}
    body={{ kind: "table", table: <DataTable data={logs.data?.results ?? []} listState={list}
      ordering={list.values.ordering} onOrderingChange={ordering => list.update({ ordering })}
      columns={[
        { key: "action", header: t`Activity`, sortable: true, render: log => <div><span className="font-semibold">{log.actor_display ?? (log.actor_not_carried ? t`Name not carried over by the move` : t`System`)}</span><p>{log.action_label}</p></div> },
        { key: "target_type", header: t`Target`, render: log => <span className="break-all">{log.target_type}:{log.target_id}</span> },
        { key: "created_at", header: t`When`, sortable: true, render: log => <div><p className="tabular-nums">{formatDateTime(log.created_at)}</p><p className="text-muted"><RelativeTime date={log.created_at} /></p></div> },
        { key: "details", header: t`Details`, render: log => <AuditLogDetails action={log.action} actionLabel={log.action_label} meta={log.meta} redacted={log.meta_redacted} /> },
      ]} /> }}
    pagination={{ page: list.page, pageSize: 24, count: logs.data?.count ?? 0, onChange: page => list.setPage(page), query: logs, onGone: list.replacePage }} /></>;
}
