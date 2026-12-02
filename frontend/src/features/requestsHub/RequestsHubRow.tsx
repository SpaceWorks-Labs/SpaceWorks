import { t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorText, ListRow, OverflowMenu, RelativeTime, StatusPill } from "../../components/ui";
import { toast } from "../../components/ui/toastStore";
import { formatDate } from "../../lib/format";
import { attentionHref, type AttentionRouting } from "../staff/panels/dashboardAreas/attention";
import { bulkErrorText } from "../staff/bulk/BulkDecisionBar";
import { DecisionDialog } from "./DecisionDialog";
import { decisionLabel, statusLabel, statusTone, typeLabel } from "./requestsHubLabels";
import { NEEDS_REASON, useQuickDecision, type HubRow } from "./requestsHubApi";

type Props = { row: HubRow; makerspaceId: number; routing: AttentionRouting; onOnlyRequester: (id: number, name: string) => void };

/**
 * One waiting item. The whole row opens the domain page that owns it; the right slot holds the inline decisions
 * (when the type's bulk route accepts one) and a menu, as siblings of the row link so controls never nest.
 */
export function RequestsHubRow({ row, makerspaceId, routing, onOnlyRequester }: Props) {
  const [asking, setAsking] = useState<string | null>(null);
  const decide = useQuickDecision(makerspaceId);
  const href = attentionHref(row.link, routing);
  const title = row.title || typeLabel(row.type);
  const run = (decision: string, reason = "") => decide.mutate({ row, decision, reason }, {
    // Polite, non-focus-stealing confirmation; the row leaves the list when the hub refetches.
    onSuccess: () => { setAsking(null); toast(t`${decisionLabel(decision)}: ${title}. Done.`, { tone: "success" }); },
  });
  // The bulk route's 409 names the refused row and why; reuse its plain-words copy.
  const failure = decide.error ? bulkErrorText(decide.error, [{ id: Number(row.id), label: title }]) : "";
  const due = row.due_at ? (row.overdue ? t`Overdue since ${formatDate(row.due_at)}` : t`Due ${formatDate(row.due_at)}`) : "";
  const meta = <>
    {[row.title ? typeLabel(row.type) : "", row.requester?.name ?? "", row.subtitle].filter(Boolean).join(" · ") || null}
    {row.title || row.requester ? " · " : null}<RelativeTime date={row.created_at} inline />
    {due ? <> · <span className={row.overdue ? "font-semibold text-danger" : undefined}>{due}</span></> : null}
    {row.assignee ? <> · {t`Assigned to ${row.assignee.name}`}</> : null}
  </>;
  const menu = [
    ...(href ? [{ label: t`Open`, href }] : []),
    ...(row.requester ? [{ label: t`Only requests from ${row.requester.name}`, onClick: () => onOnlyRequester(row.requester!.id, row.requester!.name) }] : []),
  ];
  return <div className="grid gap-1">
    <ListRow title={title} href={href} meta={meta}
      identity={row.requester ? { kind: "avatar", name: row.requester.name, seed: String(row.requester.id) }
        : { kind: "icon", icon: row.overdue ? "TriangleAlert" : "Clock", tone: row.overdue ? "danger" : "neutral" }}
      right={<span className="flex flex-wrap items-center gap-2">
        {/* Text, not colour alone: the pill carries the status word and "Overdue" is spelled out in the meta. */}
        <StatusPill tone={row.overdue ? "danger" : statusTone(row.status)} label={statusLabel(row.status)} />
        {row.quick_actions.map(decision => {
          const reject = NEEDS_REASON.has(decision);
          const busy = decide.isPending && decide.variables?.decision === decision;
          return <button key={decision} type="button" disabled={decide.isPending}
            className={`${reject ? "desk-button" : "desk-button-primary"} min-h-11`}
            aria-label={`${decisionLabel(decision)}: ${title}`}
            onClick={() => reject ? setAsking(decision) : run(decision)}>
            {busy ? t`Saving…` : decisionLabel(decision)}
          </button>;
        })}
        {menu.length ? <OverflowMenu actions={menu} label={t`More for ${title}`} /> : null}
      </span>} />
    {failure && !asking ? <ErrorText message={failure} /> : null}
    {asking ? <DecisionDialog decision={asking} title={title} pending={decide.isPending} error={failure}
      onCancel={() => { setAsking(null); decide.reset(); }} onConfirm={reason => run(asking, reason)} /> : null}
  </div>;
}
