import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import type { ReactNode } from "react";
import { OverflowMenu, ProgressBar, RelativeTime, StatusPill, type Tone } from "../../../components/ui";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import { formatPercent } from "../../../lib/format";
import { persistSelectedMakerspace } from "../staffTabs";
import { cardActions, type DialogKind } from "./cardActions";
import { limitLabel } from "./limitCopy";
import { hostingTypeLabels } from "./HostingTypeControl";
import { percentLevel, STATE_LABELS, type HealthCard, type SpaceState } from "./spacesApi";

const STATE_TONES: Record<SpaceState, Tone> = { active: "success", read_only: "warn", suspended: "danger", archived: "neutral",
  scheduled: "warn", importing: "info", aborted: "danger" };

/** The superadmin's console opens a space by remembering it as the platform session's choice. */
export function openSpaceConsole(card: Pick<HealthCard, "id">) {
  persistSelectedMakerspace(card.id, "platform");
  window.location.assign(consoleSessionHref("/admin/dashboard", "platform"));
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="text-sm text-ink [overflow-wrap:anywhere]">{children}</dd></div>;
}

export function HealthCardView({ card, managedPlans, onOpen, onDetails }: {
  card: HealthCard; managedPlans: boolean; onOpen: (kind: DialogKind) => void; onDetails: () => void;
}) {
  const peak = card.usage_peak_percent;
  const level = percentLevel(peak);
  const own = card.hosted === false; // decision 236: an own space has no limits to meter
  // The resource closest to its limit, named so the superadmin knows what to look at.
  const top = [...(card.usage?.resources ?? [])].filter(row => row.percent !== null)
    .sort((a, b) => (b.percent ?? 0) - (a.percent ?? 0))[0];
  const drill = card.backups.last_drill;
  const percent = peak === null ? null : formatPercent(Math.round(peak) / 100, { maximumFractionDigits: 0 });
  const usage = percent === null ? t`Unlimited` : level === "limit" ? t`${percent} · At limit`
    : level === "warning" ? t`${percent} · Near limit` : percent;
  return <article aria-label={card.name} className="grid min-w-0 gap-4 rounded-2xl border border-line bg-panel p-4">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h3 className="title-section break-words">{card.name}</h3>
        <p className="text-sm text-muted">{card.public_code || card.slug}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {managedPlans && card.hosting_type ? <StatusPill label={hostingTypeLabels()[card.hosting_type]} tone={card.hosting_type === "hosted" ? "info" : "neutral"} /> : null}
        <StatusPill label={STATE_LABELS()[card.state] ?? card.state} tone={STATE_TONES[card.state] ?? "neutral"} />
      </div>
    </header>
    {card.suspended ? <p className="text-sm text-danger">{t`Suspended: ${ph({ suspendedReason: card.suspended.reason })}`}</p> : null}
    {card.read_only ? <p className="text-sm text-ink">{card.read_only.source === "trial_expired" ? t`Read-only (trial ended): ${ph({ readOnlyReason: card.read_only.reason })}` : card.read_only.source === "payment_overdue" ? t`Read-only (payment overdue): ${ph({ readOnlyReason: card.read_only.reason })}` : t`Read-only: ${ph({ readOnlyReason: card.read_only.reason })}`}</p> : null}
    {card.schedule ? <p className="text-sm text-ink">
      {card.schedule.archive_on ? <><Trans>Archives <RelativeTime date={card.schedule.archive_on} inline exact />.</Trans>{" "}</> : null}
      {card.schedule.purge_due_at ? <Trans>Purge due <RelativeTime date={card.schedule.purge_due_at} inline exact />.</Trans> : null}
    </p> : null}
    {card.schedule?.waiting_for?.length ? <div className="grid gap-1 text-sm text-danger">
      <p>{t`The scheduled purge is waiting.`}</p>
      {card.schedule.waiting_for.map(line => <p key={line}>{line}</p>)}
    </div> : null}
    {card.schedule?.last_schedule_error_at ? <p className="text-sm text-danger">
      <Trans>The last scheduled archive or purge attempt failed <RelativeTime date={card.schedule.last_schedule_error_at} inline exact />.</Trans>
    </p> : null}
    {own ? <p className="text-sm text-muted">{t`Unlimited (own space)`}</p> : <div className="grid gap-1">
      <div className="flex items-center justify-between gap-2 text-sm"><span className="text-muted">{top && peak !== null ? t`Highest usage: ${ph({ limitLabel: limitLabel(top.key, top.label) })}` : t`Highest usage`}</span>
        <span className="tabular-nums text-ink">{usage}</span></div>
      {peak !== null ? <ProgressBar value={peak / 100} label={t`${ph({ cardName: card.name })} highest usage`} tone={level === "limit" ? "danger" : level === "warning" ? "warn" : "accent"} /> : null}
    </div>}
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      <Fact label={t`Last activity`}>{card.last_activity_at ? <RelativeTime date={card.last_activity_at} /> : t`None yet`}</Fact>
      <Fact label={t`Last backup`}>{card.backups.last_backed_up_at ? <RelativeTime date={card.backups.last_backed_up_at} /> : t`Never`}</Fact>
      <Fact label={t`Restore drill`}>{drill ? (drill.outcome === "passed" ? t`Passed` : t`Failed`) : t`Never run`}</Fact>
      <Fact label={t`Security`}>{t`${ph({ blockedAccounts: card.security.blocked_accounts })} blocked · ${ph({ lockedSettings: card.security.locked_settings })} locked`}</Fact>
      <Fact label={t`Open issues`}>{card.open_issues}</Fact>
      <Fact label={t`Modules`}>{card.modules.length}</Fact>
      <Fact label={t`Managers`}>{card.managers.length ? card.managers.map(row => row.name || row.email).join(", ") : t`None`}</Fact>
      {card.plan ? <Fact label={t`Plan`}>{card.plan.trial_ends_at
        ? <Trans>{ph({ name: card.plan.name })} · trial ends <RelativeTime date={card.plan.trial_ends_at} inline exact /></Trans> : card.plan.name}</Fact> : null}
    </dl>
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className="desk-button" onClick={onDetails}>{t`Details`}</button>
      {card.archived_at === null && card.lifecycle_state === "active" ? <button type="button" className="desk-button" onClick={() => openSpaceConsole(card)}>{t`Open console`}</button> : null}
      <OverflowMenu label={t`Manage`} showLabel actions={cardActions(card, managedPlans, onOpen)} />
    </div>
  </article>;
}
