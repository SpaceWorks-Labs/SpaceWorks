import { LogoLoader } from "../../../components/LogoLoader";
import { formatLocale } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";

import { useStaffGet } from "./shared";
import { useUnitLimited } from "../units/unitLimit";
import { ActivityItem, ActivityRail, EmptyState, ErrorBlock, StatusPill } from "../../../components/ui";
import type { TimelineEvent as ApiTimelineEvent } from "../../../generated/api";

type Actor = { username: string; role: string };
type TimelineEvent = {
  kind: string;
  at: string;
  actor: Actor | null;
  detail: Record<string, unknown>;
  evidence_id: number | null;
  // `null` means only "no retention-state row" -- never proof the photo bytes exist.
  evidence_retention?: { state: "expiring" | "expired" | "unusable"; object_expired_at: string | null } | null;
} & Pick<ApiTimelineEvent, "actor_not_carried">;
type RequestTimelineResponse = { request_id: number; limit: number; truncated: boolean; events: TimelineEvent[] };
type AssetGroup = { asset_id: number | null; asset_tag: string; serial_number: string; status: string; events: TimelineEvent[] };
type QuantitySummary = {
  loan_count: number;
  direct_loan_count: number;
  issued_quantity: number;
  returned_quantity: number;
  damaged_quantity: number;
  missing_quantity: number;
  active_quantity: number;
};
type ChainResponse = {
  product_id: number;
  product_name: string;
  tracking_mode: string;
  limit: number;
  truncated: boolean;
  events: TimelineEvent[];
  asset_groups: AssetGroup[];
  quantity_summary: QuantitySummary | null;
};

export function RequestTimelineBlock({ requestId }: { requestId: number }) {
  const timeline = useStaffGet<RequestTimelineResponse>(["request-timeline", requestId], `/admin/requests/${requestId}/timeline?limit=200`);
  return (
    <div className="mt-4 rounded-xl border border-line bg-panel p-4">
      <h4 className="title-section">{t`Loan timeline`}</h4>
      <QueryState loading={timeline.isLoading} error={timeline.error} retry={() => { void timeline.refetch(); }} empty={!timeline.data?.events.length} emptyLabel={t`No timeline events yet.`} />
      {timeline.data ? <EventList events={timeline.data.events} truncated={timeline.data.truncated} /> : null}
    </div>
  );
}

export function ChainOfCustodyBlock({ productId, makerspaceId }: { productId: number; makerspaceId: number }) {
  const [open, setOpen] = useState(false);
  const limited = useUnitLimited(makerspaceId, open);
  const chain = useStaffGet<ChainResponse>(["chain-of-custody", productId], `/admin/inventory/${productId}/chain-of-custody?limit=200`, open);
  return (
    <div className="grid gap-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="title-section">{t`Chain of custody`}</h3>
        <button className="desk-button-ghost" type="button" onClick={() => setOpen((value) => !value)}>{open ? t`Hide` : t`Open`}</button>
      </div>
      {limited ? <p role="note" className="text-sm text-muted">{t({ id: "inventory.custody.unitLimited", message: "Your role is limited to one unit, so you see only the loans of people in it. The item may also be out with someone else." })}</p> : null}
      {open ? <QueryState loading={chain.isLoading} error={chain.error} retry={() => { void chain.refetch(); }} empty={!chain.data?.events.length} emptyLabel={t`No custody events yet.`} /> : null}
      {open && chain.data?.quantity_summary ? <QuantitySummaryView summary={chain.data.quantity_summary} /> : null}
      {open && chain.data?.asset_groups.length ? <AssetGroups groups={chain.data.asset_groups} /> : null}
      {open && chain.data ? <EventList events={chain.data.events} truncated={chain.data.truncated} /> : null}
    </div>
  );
}

function QueryState({ loading, error, retry, empty, emptyLabel }: { loading: boolean; error?: Error | null; retry: () => void; empty: boolean; emptyLabel: string }) {
  if (loading) return <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" />;
  if (error) return <ErrorBlock error={error} resource={t`loan history`} onRetry={retry} />;
  if (empty) return <EmptyState message={emptyLabel} />;
  return null;
}

function AssetGroups({ groups }: { groups: AssetGroup[] }) {
  return (
    <div className="grid gap-2">
      {groups.map((group) => (
        <div key={group.asset_id ?? group.asset_tag} className="rounded-xl border border-line bg-surface p-4 text-sm">
          <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">{group.asset_tag || t`Asset #${ph({ assetId: String(group.asset_id) })}`} <StatusPill label={humanize(group.status)} tone="neutral" /></p>
          <p className="text-muted [overflow-wrap:anywhere]">{group.events.map((event) => humanize(String(event.detail.outcome ?? event.kind))).join(" | ")}</p>
        </div>
      ))}
    </div>
  );
}

function QuantitySummaryView({ summary }: { summary: QuantitySummary }) {
  const parts = [
    plural(ph({ loanCount: summary.loan_count }), { one: "# reviewed loan", other: "# reviewed loans" }),
    plural(ph({ directLoanCount: summary.direct_loan_count }), { one: "# direct loan", other: "# direct loans" }),
    t`${ph({ issuedQuantity: summary.issued_quantity })} issued`,
    t`${ph({ returnedQuantity: summary.returned_quantity })} returned`,
    t`${ph({ damagedQuantity: summary.damaged_quantity })} damaged`,
    t`${ph({ missingQuantity: summary.missing_quantity })} missing`,
    t`${ph({ activeQuantity: summary.active_quantity })} active`,
  ];
  return <p className="text-xs text-muted">{parts.join(" | ")}</p>;
}

function EventList({ events, truncated }: { events: TimelineEvent[]; truncated: boolean }) {
  if (!events.length) return null;
  return (
    <ActivityRail title={t`History`}>
      {events.map((event, index) => (
        <ActivityItem exact key={`${event.kind}-${String(event.detail.id ?? index)}-${event.at}`} actor={event.actor ? formatActor(event.actor) : event.actor_not_carried ? t`Name not carried over by the move` : t`Space Works`} date={event.at}>
          {/* Audit meta can carry long IDs, keys and URLs; let them break instead of widening the drawer. */}
          <span className="font-medium text-ink [overflow-wrap:anywhere]">
            {event.kind === "audit" ? String(event.detail.action_label ?? t`Audit entry`) : humanize(event.kind)}
          </span>
          {event.evidence_id ? t` · evidence #${ph({ evidenceId: event.evidence_id })}` : ""}
          {event.evidence_retention ? t` (photo ${ph({ retentionLabel: retentionLabel(event.evidence_retention) })})` : ""}
          {event.kind === "audit" ? <AuditDetail detail={event.detail} /> : <DetailText detail={event.detail} />}
        </ActivityItem>
      ))}
      {truncated ? <li className="text-muted">{t`History truncated at the requested limit.`}</li> : null}
    </ActivityRail>
  );
}

function DetailText({ detail }: { detail: Record<string, unknown> }) {
  const parts = ["product_name", "asset_tag", "outcome", "context", "issue_type", "quantity", "remark", "note"]
    .map((key) => detail[key])
    .filter((value) => value !== undefined && value !== null && value !== "")
    .map(String);
  return parts.length ? <span className="[overflow-wrap:anywhere]"> | {parts.join(" | ")}</span> : null;
}

function AuditDetail({ detail }: { detail: Record<string, unknown> }) {
  const meta = (detail.meta ?? {}) as Record<string, unknown>;
  const parts = Object.entries(meta).map(([key, value]) => `${key}: ${String(value)}`);
  if (detail.meta_redacted) parts.push(t`some details withheld`);
  return parts.length ? <span className="[overflow-wrap:anywhere]"> | {parts.join(" | ")}</span> : null;
}

function retentionLabel(retention: NonNullable<TimelineEvent["evidence_retention"]>) {
  if (retention.state === "unusable") return t`cannot be used: the stored file did not pass the checks`;
  return retention.state === "expired"
    ? t`bytes expired${ph({ objectExpiredAt: retention.object_expired_at ? ` ${formatDate(retention.object_expired_at)}` : "" })}`
    : t`scheduled to expire`;
}

function formatActor(actor: Actor) {
  return actor.username;
}

function humanize(value: string) {
  return value.replace(/_/g, " ").replace(/^\w/, (match) => match.toUpperCase());
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(formatLocale());
}
