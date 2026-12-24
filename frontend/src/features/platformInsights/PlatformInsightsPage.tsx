import { formatDate, formatDateTime } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { DashboardLayout } from "../../components/layouts";
import { getAccessToken, staffRequest } from "../../lib/api";
import { browserSessionIdentity } from "../../lib/api/reauthentication";
import { eventErrorText } from "../staff/eventUi";
import { activitySection, securitySection, storageSection, type InsightsActivity, type InsightsSecurity, type InsightsStorage } from "./PlatformInsightsWide";
import { blockingError, refreshFailedCallout } from "../../components/layouts/refreshFailure";
import { isRetryable } from "../../lib/api/errors";
import { ScrollRegion } from "../../components/ui/ScrollRegion";
type Insights = {
  window: { starts_at: string; ends_at: string };
  growth: { date: string; accounts: number; makerspaces: number }[];
  staff_mfa: { active: number; enabled: number; without_mfa: number; adoption_percent: number | null };
  outbox: { kind: string; pending: number; failed: number; oldest_pending_at: string | null }[];
  // Parity E-B8 (A16); optional until every server answers with them.
  activity?: InsightsActivity | null; security?: InsightsSecurity; storage?: InsightsStorage;
};
// Outbox groups the backend reports (operations/platform_insights.py), as people read them.
const outboxKindLabel = (kind: string) => ({ email: t`Email`, personal_envelope: t`Personal messages waiting to fan out`,
  personal_delivery: t`Personal message deliveries` } as Record<string, string>)[kind] ?? kind.replace(/_/g, " ");
// The window bounds and growth rows are UTC calendar days; format them as such, not in the viewer's zone.
const utcDay = (value: string) => formatDate(value, { dateStyle: "medium", timeZone: "UTC" });

export function PlatformInsightsPage() {
  const query = useQuery({ queryKey: ["platform-insights", browserSessionIdentity(getAccessToken("platform"))], queryFn: () => staffRequest<Insights>("/admin/platform/insights/", {}, "platform"), refetchInterval: 60000 });
  const row = query.data;
  return <DashboardLayout header={{ eyebrow: t`Platform`, title: t`Platform insights`, subtitle: t`Counts across the platform over the last 30 days.` }} state={{ status: query.isLoading ? "loading" : blockingError(query) ? "error" : "ready", notice: refreshFailedCallout(query), error: query.error ? eventErrorText(query.error) : undefined, onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined }}
    stats={row ? [{ label: t`Active staff`, value: row.staff_mfa.active }, { label: t`MFA enabled`, value: row.staff_mfa.enabled }, { label: t`Without MFA`, value: row.staff_mfa.without_mfa }, { label: t`MFA adoption`, value: row.staff_mfa.adoption_percent === null ? "—" : `${row.staff_mfa.adoption_percent}%` }] : []}
    main={[{ title: t`Account and makerspace growth`, empty: { message: t`No growth data for this window.` }, isEmpty: row?.growth.length === 0,
      content: row ? <ScrollRegion label={t`Account and makerspace growth`} className="rounded-2xl border border-line bg-panel p-4"><table className="w-full text-left text-sm"><caption className="mb-2 text-left text-muted">{t`${ph({ utcDay: utcDay(row.window.starts_at) })} to ${ph({ endsAt: utcDay(row.window.ends_at) })}`}</caption><thead><tr><th scope="col" className="p-2">{t`Date`}</th><th scope="col" className="p-2">{t`Accounts`}</th><th scope="col" className="p-2">{t`Makerspaces`}</th></tr></thead><tbody>{row.growth.map(day => <tr key={day.date}><th scope="row" className="p-2 font-normal">{utcDay(day.date)}</th><td className="p-2 tabular-nums">{day.accounts}</td><td className="p-2 tabular-nums">{day.makerspaces}</td></tr>)}</tbody></table></ScrollRegion> : null },
    { title: t`Notification outbox`, empty: { message: t`No pending or failed delivery groups.` }, isEmpty: row?.outbox.length === 0,
      content: row ? <ul className="grid gap-3">{row.outbox.map(item => <li key={item.kind} className="grid gap-2 rounded-2xl border border-line bg-panel p-4"><h3 className="font-semibold">{outboxKindLabel(item.kind)}</h3><p className="text-sm">{t`${ph({ pending: item.pending })} pending · ${ph({ failed: item.failed })} failed`}</p><p className="text-xs text-muted">{item.oldest_pending_at ? t`Oldest pending: ${ph({ oldestPendingAt: formatDateTime(item.oldest_pending_at) })}` : t`Oldest pending: none`}</p></li>)}</ul> : null },
    ...(row && row.activity !== undefined ? [activitySection(row.activity)] : []),
    ...(row?.security ? [securitySection(row.security)] : []),
    ...(row?.storage ? [storageSection(row.storage)] : [])]} />;
}
