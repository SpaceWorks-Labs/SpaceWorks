import { ph, t } from "@lingui/core/macro";
import { useContext, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { StaffListContext } from "../staff/StaffListContext";
import { StructuredApiError } from "../../lib/api/errors";
import { ErrorText, ListRow, OverflowMenu, RelativeTime, StatusPill } from "../../components/ui";
import { formatDate, knownZone, otherZone } from "../../lib/format";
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
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone); // a due day is the space's (decision 2306)
  // ...and says so when the reader is elsewhere (space-clock-r2 F5).
  const dueOptions: Intl.DateTimeFormatOptions = { year: "numeric", month: "short", day: "numeric", timeZone: spaceZone,
    timeZoneName: otherZone(spaceZone) ? "short" : undefined };
  const decide = useQuickDecision(makerspaceId);
  const href = attentionHref(row.link, routing);
  const title = row.title || typeLabel(row.type);
  const submitting = useRef(false);
  const run = (decision: string, reason = "") => {
    if (submitting.current) return;
    submitting.current = true;
    decide.mutate({ row, decision, reason }, {
      onSuccess: () => { setAsking(null); }, // the success toast is the hook's: this row may unmount first
      onSettled: () => { submitting.current = false; },
    });
  };
  const previous = decide.variables;
  const retry = decide.error && previous && (!(decide.error instanceof StructuredApiError) || decide.error.status >= 500)
    ? () => run(previous.decision, previous.reason) : undefined;
  // The bulk route's 409 names the refused row and why; reuse its plain-words copy.
  const failure = decide.error ? bulkErrorText(decide.error, [{ id: Number(row.id), label: title }]) : "";
  const due = row.due_at ? (row.overdue ? t`Overdue since ${ph({ dueAt: formatDate(row.due_at, dueOptions) })}` : t`Due ${ph({ dueAt: formatDate(row.due_at, dueOptions) })}`) : "";
  const meta = <>
    {[row.title ? typeLabel(row.type) : "", row.requester?.name ?? "", row.subtitle].filter(Boolean).join(" · ") || null}
    {row.title || row.requester ? " · " : null}<RelativeTime date={row.created_at} inline />
    {due ? <> · <span className={row.overdue ? "font-semibold text-danger" : undefined}>{due}</span></> : null}
    {row.assignee ? <> · {t`Assigned to ${ph({ assigneeName: row.assignee.name })}`}</> : null}
  </>;
  const menu = [
    ...(href ? [{ label: t`Open`, href }] : []),
    ...(row.requester?.id ? [{ label: t`Only requests from ${ph({ requesterName: row.requester.name })}`, onClick: () => onOnlyRequester(row.requester!.id!, row.requester!.name) }] : []),
  ];
  return <div className="grid gap-1">
    <ListRow title={title} href={href} meta={meta}
      identity={row.requester ? { kind: "avatar", name: row.requester.name, seed: String(row.requester.id) }
        : { kind: "icon", icon: row.overdue ? "TriangleAlert" : "Clock", tone: row.overdue ? "danger" : "neutral" }}
      right={<span className="flex flex-wrap items-center gap-2">
        {/* Text, not colour alone: the pill carries the status word and "Overdue" is spelled out in the meta. */}
        <StatusPill tone={row.overdue ? "danger" : statusTone(row.status)} label={statusLabel(row.status)} />
        {row.has_answers && href ? <Link className="desk-button min-h-11" to={href} aria-label={t`Read the answers: ${title}`}>{t`Read the answers`}</Link> : null}
        {row.quick_actions.map(decision => {
          const reject = NEEDS_REASON.has(decision);
          const busy = decide.isPending && decide.variables?.decision === decision;
          return <button key={decision} type="button" disabled={decide.isPending}
            className={`${reject ? "desk-button" : "desk-button-primary"} min-h-11`}
            aria-label={`${decisionLabel(decision)}: ${title}`}
            onClick={() => { if (reject) { decide.reset(); setAsking(decision); } else run(decision); }}>
            {busy ? t`Saving…` : decisionLabel(decision)}
          </button>;
        })}
        {menu.length ? <OverflowMenu actions={menu} label={t`More for ${title}`} /> : null}
      </span>} />
    {failure && !asking ? <ErrorText message={failure} onRetry={retry} /> : null}
    {asking ? <DecisionDialog decision={asking} title={title} pending={decide.isPending} error={failure} onRetry={retry}
      onCancel={() => { setAsking(null); decide.reset(); }} onConfirm={reason => run(asking, reason)} /> : null}
  </div>;
}
