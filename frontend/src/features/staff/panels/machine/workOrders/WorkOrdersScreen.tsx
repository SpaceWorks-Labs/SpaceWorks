import { formatCalendarDate } from "../../../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ListLayout } from "../../../../../components/layouts";
import { ListRow, StatusPill } from "../../../../../components/ui";
import type { Machine } from "../../../machinesApi";
import { opsQueryState } from "../../../opsPresentation";
import { SavedViewsMenu } from "../../../SavedViewsMenu";
import { WorkOrderCreateDialog } from "./WorkOrderCreateDialog";
import { WorkOrderDetail } from "./WorkOrderDetail";
import { PRIORITY_LABELS, STATUS_LABELS, priorityTone, statusTone, useWorkOrderPage, type WorkOrder } from "./workOrdersApi";
import { useDebouncedValue } from "../../../../../lib/useDebouncedValue";

const FILTERS = [
  { key: "open", label: t`Open`, query: "status=open,in_progress,on_hold", statuses: ["open", "in_progress", "on_hold"] },
  { key: "closed", label: t`Closed`, query: "status=done,cancelled", statuses: ["done", "cancelled"] },
  { key: "all", label: t`All`, query: "", statuses: ["open", "in_progress", "on_hold", "done", "cancelled"] },
] as const;
const PAGE_SIZE = 24;

/** The work-order list (`?view=work-orders`) and, with `&work_order=<id>`, one order's detail. */
export function WorkOrdersScreen({ makerspaceId, machines, onBack }: { makerspaceId: number; machines: Machine[]; onBack: () => void }) {
  const [params, setParams] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const filter = FILTERS.find(row => row.key === params.get("wo_status")) ?? FILTERS[0];
  const selectedId = Number(params.get("work_order")) || null;
  // A16: the machine filter (`wo_machine`) narrows on the server, like the status tabs.
  const machine = /^\d+$/.test(params.get("wo_machine") ?? "") ? params.get("wo_machine")! : "";
  // UX-PRO-FIX-2: server search (`wo_q`), one page at a time (`wo_page`) and per-status tab counts.
  const search = params.get("wo_q") ?? "";
  const term = useDebouncedValue(search.trim());
  const page = Math.max(1, Number(params.get("wo_page")) || 1);
  const narrow = [machine ? `machine=${machine}` : "", term ? `q=${encodeURIComponent(term)}` : ""].filter(Boolean).join("&");
  const listQuery = [filter.query, narrow].filter(Boolean).join("&");
  // The detail reads its order by id: a just-closed order, or one on another page, still opens.
  const orders = useWorkOrderPage(makerspaceId, selectedId ? `id=${selectedId}` : listQuery, selectedId ? 1 : page);
  const setParam = (key: string, value: string | null, replace = false) => setParams(current => {
    const next = new URLSearchParams(current);
    if (value === null) next.delete(key); else next.set(key, value);
    if (key !== "wo_page" && key !== "work_order") next.delete("wo_page");
    return next;
  }, { replace });
  const rows = orders.data?.results ?? [];
  const counts = orders.data?.status_counts;
  const tabCount = (statuses: readonly string[]) => counts ? statuses.reduce((sum, key) => sum + (counts[key as keyof typeof counts] ?? 0), 0) : undefined;
  if (selectedId) return <WorkOrderDetail makerspaceId={makerspaceId} order={rows.find(row => row.id === selectedId)} state={opsQueryState(orders, "work order")}
    onBack={() => setParam("work_order", null)} />;
  return <>
    <ListLayout header={{ title: t`Work orders`, subtitle: t`Repairs and jobs on your machines, from report to fix.`,
      primary: { label: t`New work order`, icon: "Plus", onClick: () => setCreating(true) }, secondary: { label: t`All machines`, onClick: onBack } }}
      tabs={FILTERS.map(row => ({ key: row.key, label: row.label, href: "#", count: tabCount(row.statuses) }))} activeTab={filter.key} onTabChange={key => setParam("wo_status", key)}
      filters={{ activeCount: machine ? 1 : 0, onClear: () => setParam("wo_machine", null),
        search: { label: t`Search work orders`, placeholder: t`Title or #number`, value: search, onChange: value => setParam("wo_q", value || null) },
        views: <SavedViewsMenu makerspaceId={makerspaceId} entity="work_orders" state={{ status: filter.key, machine }}
          onRestore={state => setParams(current => { const next = new URLSearchParams(current);
            next.set("wo_status", state.status || "open"); if (state.machine) next.set("wo_machine", state.machine); else next.delete("wo_machine"); return next; })} />,
        controls: <label className="eyebrow grid gap-1">{t`Machine`}
          <select className="desk-input" value={machine} onChange={event => setParam("wo_machine", event.target.value || null)}>
            <option value="">{t`All machines`}</option>{machines.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
          </select></label> }} filtered={Boolean(machine || term)}
      filteredEmpty={term ? { message: t`No work orders match “${term}” here.`, action: { label: t`Clear search`, onClick: () => setParam("wo_q", null) } }
        : { message: t`No work orders on this machine here.`, action: { label: t`All machines`, onClick: () => setParam("wo_machine", null) } }}
      pagination={{ page, pageSize: PAGE_SIZE, count: orders.data?.count ?? 0, query: orders, onChange: next => setParam("wo_page", next > 1 ? String(next) : null),
        onGone: next => setParam("wo_page", next > 1 ? String(next) : null, true) }}
      state={opsQueryState(orders, "work orders")} isEmpty={!rows.length}
      empty={{ message: filter.key === "open" ? t`No open work orders. Report a problem with New work order.` : t`No work orders here yet.` }}
      body={{ kind: "rows", rows: rows.map(order => <WorkOrderRow key={order.id} order={order} onOpen={() => setParam("work_order", String(order.id))} />) }} />
    {creating ? <WorkOrderCreateDialog makerspaceId={makerspaceId} machines={machines} onClose={() => setCreating(false)}
      onCreated={order => setParam("work_order", String(order.id))} /> : null}
  </>;
}

export function WorkOrderRow({ order, onOpen }: { order: WorkOrder; onOpen: () => void }) {
  return <ListRow title={order.title} onClick={onOpen} identity={{ kind: "icon", icon: "Wrench", tone: "accent" }}
    meta={[order.subject_label, order.due_on ? t`Due ${ph({ dueOn: formatCalendarDate(order.due_on) })}` : "", order.takes_machine_down ? t`Takes the machine down` : ""].filter(Boolean).join(" · ")}
    right={<span className="flex flex-wrap gap-1.5"><StatusPill tone={statusTone(order.status)} label={STATUS_LABELS[order.status]} />
      {order.priority !== "normal" ? <StatusPill tone={priorityTone(order.priority)} label={PRIORITY_LABELS[order.priority]} /> : null}</span>} />;
}
