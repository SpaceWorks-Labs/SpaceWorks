import { formatDate } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ListLayout } from "../../../components/layouts";
import { ListRow, StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import type { Makerspace } from "../panels/shared";
import { opsQueryState } from "../opsPresentation";
import { useUrlListState } from "../../../lib/useUrlListState";
import { SavedViewsMenu } from "../SavedViewsMenu";
import { useCrossLink } from "../crossLinks/staffHref";
import { OpenIssueDialog } from "./OpenIssueDialog";
import { AREA_LABELS, STATE_LABELS, stateTone, useIssues, useMyJobs, type Issue, type IssueState } from "./repairsApi";

/** Queue tabs (DEEP-UX-4): what each state bucket holds; counts come from the server's `state_counts`. */
export function repairQueues(): { key: string; label: string; states: IssueState[] }[] {
  return [
    { key: "open", label: t`Open`, states: ["reported", "triaged", "assigned", "in_progress"] },
    { key: "reported", label: t`New reports`, states: ["reported"] },
    { key: "working", label: t`Being fixed`, states: ["triaged", "assigned", "in_progress"] },
    { key: "done", label: t`Fixed and closed`, states: ["fixed", "closed", "rejected"] },
  ];
}

/** The server query for one queue; reusable by any list of repair work (filters are plain values). */
export function repairQueueQuery({ state, page, area = "", assigned = "" }: { state: string; page: number; area?: string; assigned?: string }) {
  const queue = repairQueues().find(row => row.key === state) ?? repairQueues()[0];
  return `state=${queue.states.join(",")}&page=${page}${area ? `&area=${area}` : ""}${assigned === "me" ? "&assigned=me" : ""}`;
}

/** The repairs queue (managers) or "My jobs" (a Technician's assigned jobs), 24 per page. Queue, area,
 * "assigned to me" and page live in the URL (`rp_*`) so a saved view (A17) or a shared link restores them. */
export function IssueQueue({ makerspace, mine, canOpen, onOpen }: {
  makerspace: Makerspace; mine: boolean; canOpen: boolean; onOpen: (id: number) => void;
}) {
  const list = useUrlListState({ state: "open", area: "", assigned: "", page: "1" }, "rp_");
  const queues = repairQueues();
  const filter = queues.find(row => row.key === list.values.state) ?? queues[0];
  const page = list.page;
  const [opening, setOpening] = useState(false);
  const queue = useIssues(makerspace.id, repairQueueQuery({ state: filter.key, page, area: list.values.area, assigned: list.values.assigned }), !mine);
  const own = useMyJobs(makerspace.id, page, mine);
  const query = mine ? own : queue;
  const rows = query.data?.results ?? [];
  const counts = mine ? undefined : (queue.data as { state_counts?: Partial<Record<IssueState, number>> } | undefined)?.state_counts;
  const narrowed = Boolean(list.values.area || list.values.assigned);
  const clear = () => list.update({ area: "", assigned: "" });
  return <>
    <ListLayout header={{ title: mine ? t`My jobs` : t`Repairs`, subtitle: mine
      ? t`Repair jobs assigned to you. Open one to log visits, parts and the fix.`
      : t`Problems members reported and repair jobs staff opened, from report to fix.`,
      primary: canOpen && !mine ? { label: t`New repair job`, icon: "Plus", onClick: () => setOpening(true) } : undefined }}
      tabs={mine ? undefined : queues.map(row => ({ key: row.key, label: row.label,
        count: counts ? row.states.reduce((sum, state) => sum + (counts[state] ?? 0), 0) : undefined }))} activeTab={filter.key}
      onTabChange={key => list.setFilter("state", key)}
      filters={mine ? undefined : { views: <SavedViewsMenu makerspaceId={makerspace.id} entity="repairs" state={list.values} onRestore={list.restore} />,
        activeCount: [list.values.area, list.values.assigned].filter(Boolean).length, onClear: clear,
        chips: [
          ...(list.values.area ? [{ key: "area", label: AREA_LABELS[list.values.area as Issue["area"]] ?? list.values.area, onRemove: () => list.setFilter("area", "") }] : []),
          ...(list.values.assigned ? [{ key: "assigned", label: t`Assigned to me`, onRemove: () => list.setFilter("assigned", "") }] : []),
        ],
        controls: <div className="grid gap-3">
          <label className="eyebrow grid gap-1">{t`Area`}<select className="desk-input min-h-11" value={list.values.area} onChange={event => list.setFilter("area", event.target.value)}>
            <option value="">{t`Every area`}</option>
            {(Object.keys(AREA_LABELS) as Issue["area"][]).map(area => <option key={area} value={area}>{AREA_LABELS[area]}</option>)}</select></label>
          <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={list.values.assigned === "me"}
            onChange={event => list.setFilter("assigned", event.target.checked ? "me" : "")} />{t`Only jobs assigned to me`}</label>
        </div> }}
      filtered={narrowed}
      state={opsQueryState(query, mine ? t`your jobs` : t`repairs`)} isEmpty={!rows.length}
      empty={{ message: mine ? t`Nothing is assigned to you right now.` : filter.key === "open" ? t`No issues here. Members' reports land in this queue.` : t`Nothing in “${ph({ filterLabel: filter.label })}” right now.` }}
      filteredEmpty={{ message: t`No repairs match these filters.`, action: { label: t`Clear filters`, onClick: clear } }}
      pagination={query.data && query.data.count > 24 ? { page, pageSize: 24, count: query.data.count, onChange: next => list.setPage(next) } : undefined}
      body={{ kind: "rows", rows: rows.map(issue => <IssueRow key={issue.id} issue={issue} onOpen={() => onOpen(issue.id)} />) }} />
    {opening ? <OpenIssueDialog makerspaceId={makerspace.id} onClose={() => setOpening(false)} onOpened={onOpen} /> : null}
  </>;
}

/** Where the repaired thing lives in the console (machine drawer, item, room), when this viewer can open it. */
function useSubjectHref(issue: Issue) {
  const link = useCrossLink();
  if (issue.subject_type === "machine") return link("machines", { machine: issue.subject_id });
  if (issue.subject_type === "inventory_product") return link("inventory", { item: issue.subject_id });
  if (issue.subject_type === "bookable_space") return link("bookings", { space: issue.subject_id });
  return undefined;
}

function IssueRow({ issue, onOpen }: { issue: Issue; onOpen: () => void }) {
  const who = issue.assignees.map(row => row.name).join(", ");
  const subjectHref = useSubjectHref(issue);
  return <ListRow title={issue.title} onClick={onOpen} identity={{ kind: "icon", icon: "Wrench", tone: "accent" }}
    meta={[`${AREA_LABELS[issue.area]}: ${issue.subject_label}`, who ? t`With ${who}` : t`Not assigned yet`,
      formatDate(issue.created_at)].filter(Boolean).join(" · ")}
    right={<span className="flex flex-wrap items-center gap-1.5"><StatusPill tone={stateTone(issue.state)} label={STATE_LABELS[issue.state]} />
      {issue.quote_state === "pending" ? <StatusPill tone="warn" label={t`Quote to approve`} /> : null}
      {issue.priority === "urgent" || issue.priority === "high" ? <StatusPill tone="danger" label={issue.priority === "urgent" ? t`Urgent` : t`High`} /> : null}
      {subjectHref ? <RouteLink href={subjectHref} className="desk-button-ghost inline-flex min-h-11 items-center">{t`Open ${ph({ subjectLabel: issue.subject_label })}`}</RouteLink> : null}
    </span>} />;
}
