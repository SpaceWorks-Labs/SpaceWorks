import { Trans } from "@lingui/react/macro";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { ListLayout, DetailLayout } from "../../../components/layouts";
import { ConfirmDialog, DetailDrawer, ErrorText, Field, ListRow, Modal, RelativeTime, StatusPill } from "../../../components/ui";
import { useSearchParams } from "react-router-dom";
import { inventoryQueryState } from "./inventoryPresentation";
import { StocktakeDiscipline } from "./StocktakeDiscipline";
import { CountSection } from "./StocktakeCountSection";
import { useUrlListState } from "../../../lib/useUrlListState";
import { usePaginatedQuery } from "../../../lib/usePaginatedQuery";
import { type Makerspace, useStaffGet } from "./shared";
import { invalidateInventoryViews } from "../queryInvalidation";
import { stocktakeStatusLabel } from "./operationsLabels";
import { BoxArt } from "../../../components/BoxSpinner";
import { definiteRefusal } from "./linkedConsumableApi";
import { ShelfChecksPanel } from "../shelf/ShelfChecksPanel";

type SkippedLine = { line_id: number; code: string; reason: string };
type ContainerOption = { id: number; label: string; location?: string };
type StocktakeRow = { variance_threshold?: number | null; approval_required?: boolean; id: number; status: string; notes: string; container: number | null; started_at?: string; blind?: boolean; lines?: { variance_quantity: number | null }[] };
export function StocktakePanel({ makerspace, isSuperadmin = false, canConfigure = false }: { makerspace: Makerspace; isSuperadmin?: boolean; canConfigure?: boolean }) {
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const openId = Number(params.get("session")) || null;
  const [createOpen, setCreateOpen] = useState(false);
  const [policyOpen, setPolicyOpen] = useState(false);
  const [checksOpen, setChecksOpen] = useState(false);
  const shelfChecks = Boolean(makerspace.enabled_features?.includes("machines.integrations"));
  const [applyTarget, setApplyTarget] = useState<number | null>(null);
  const [cancelTarget, setCancelTarget] = useState<number | null>(null);
  const [skippedLines, setSkippedLines] = useState<SkippedLine[]>([]);
  const [blind, setBlind] = useState("");
  const discipline = makerspace.enabled_features?.includes("stocktake.discipline");
  const [createNotes, setCreateNotes] = useState(() => t`Cycle count`);
  const [createContainerId, setCreateContainerId] = useState("");
  const list = useUrlListState({ status: "", page: "1" });
  const stocktakes = usePaginatedQuery<StocktakeRow>({
    key: ["stocktakes", makerspace.id, list.values.status],
    page: list.page, onPageChange: list.setPage, onPageGone: list.replacePage,
    path: `/admin/makerspace/${makerspace.id}/stocktakes?status=${encodeURIComponent(list.values.status)}`,
    resetKey: String(makerspace.id),
  });
  const containers = useStaffGet<{ results: ContainerOption[] }>(["stocktake-containers", makerspace.id], `/admin/makerspace/${makerspace.id}/containers?page_size=1000`);
  const session = useStaffGet<StocktakeRow>(["stocktake-detail", openId], openId ? `/admin/stocktakes/${openId}` : "", Boolean(openId));
  const schedules = usePaginatedQuery<{ id: number; name: string; next_due: string; is_active: boolean }>({ key: ["stocktake-schedules", makerspace.id], path: `/admin/makerspace/${makerspace.id}/stocktake-schedules`, resetKey: String(makerspace.id), enabled: Boolean(discipline && canConfigure) });
  const dueSchedule = schedules.results.find(row => row.is_active && new Date(row.next_due).getTime() <= Date.now());
  const create = useMutation({
    mutationFn: () =>
      staffRequest<StocktakeRow>(`/admin/makerspace/${makerspace.id}/stocktakes`, {
        method: "POST",
        body: JSON.stringify({
          notes: createNotes,
          ...(discipline && blind !== "" ? { blind: blind === "true" } : {}),
          container_id: createContainerId ? Number(createContainerId) : null,
        }),
      }),
    onSuccess: created => { setCreateOpen(false); setParams(current => { current.set("session", String(created.id)); return current; }); queryClient.invalidateQueries({ queryKey: ["stocktakes", makerspace.id] }); },
  });
  // screens-02a-r5 F4: whatever the answer, the count may have moved on, so its stored copy is never shown again.
  const dropStoredCount = (path: string) => {
    const queryKey = ["stocktake-detail", Number(path.split("/")[3])];
    if (queryKey[1] === openId) void queryClient.invalidateQueries({ queryKey });
    else queryClient.removeQueries({ queryKey });
  };
  const action = useMutation({
    mutationFn: async (path: string): Promise<{ skipped_lines?: SkippedLine[]; answerLost?: boolean }> => {
      try { return await staffRequest(path, { method: "POST", body: JSON.stringify({}) }); }
      catch (error) {
        // screens-02a-r4 F3: the count may be applied although the answer was lost, or an earlier press applied it.
        if (!path.endsWith("/apply-adjustments") || definiteRefusal(error)) throw error;
        const row = await staffRequest<StocktakeRow>(path.replace(/\/apply-adjustments$/, "")).catch(() => null);
        if (row?.status !== "applied") throw error;
        return { answerLost: true };
      }
    },
    onError: (_error, path) => dropStoredCount(path),
    onSuccess: (data, path) => {
      dropStoredCount(path);
      setApplyTarget(null); setCancelTarget(null);
      queryClient.invalidateQueries({ queryKey: ["stocktakes", makerspace.id] });
      if (path.endsWith("/apply-adjustments")) {
        invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
        setSkippedLines(data?.skipped_lines ?? []);
        // The skipped lines are marked on the count itself, so open it.
        if (data?.answerLost) setParams(current => { current.set("session", path.split("/")[3]); return current; });
      }
    },
  });
  const createError = create.error instanceof Error ? create.error.message : undefined;
  const actionError = action.error instanceof Error ? action.error.message : undefined;

  const href = (status: string) => { const next = new URLSearchParams(params); next.set("status", status); next.delete("page"); return `?${next}`; };
  const close = () => setParams(current => { current.delete("session"); return current; });
  const selected = session.data ?? stocktakes.results.find(row => row.id === openId);
  const nextAction = (row: StocktakeRow) => {
    if (row.status === "counting") return { label: t`Complete count`, pending: action.isPending, onClick: () => action.mutate(`/admin/stocktakes/${row.id}/complete`) };
    if ((isSuperadmin || canConfigure) && row.status === "completed") return { label: t`Approve`, pending: action.isPending, onClick: () => action.mutate(`/admin/stocktakes/${row.id}/approve`) };
    if ((isSuperadmin || canConfigure || row.approval_required === false) && row.status === "approved") return { label: t`Apply adjustments`, confirms: true, pending: action.isPending, onClick: () => { action.reset(); setApplyTarget(row.id); } };
    return undefined;
  };
  const add = { label: t`Start count`, onClick: () => setCreateOpen(true) };
  // persona-fx-lending F11: any count not yet applied can be cancelled (the server checks starter or approver).
  const cancelAction = (row: StocktakeRow) => row.status === "applied" || row.status === "cancelled" ? []
    : [{ label: t`Cancel count`, tone: "danger" as const, confirms: true, onClick: () => { action.reset(); setCancelTarget(row.id); } }];
  const detail = <><Modal open={createOpen} onClose={() => setCreateOpen(false)} title={t`Start count`} footer={<div className="flex flex-wrap justify-end gap-2"><button type="button" className="desk-button" disabled={create.isPending} onClick={() => setCreateOpen(false)}>{t`Cancel`}</button><button type="button" className="desk-button-primary" disabled={create.isPending} onClick={() => create.mutate()}>{create.isPending ? <><BoxArt size={16} mono />{t`Starting…`}</> : t`Start stocktake`}</button></div>}>
    <div className="grid gap-4"><Field label={t`Session notes`}><input className="desk-input" value={createNotes} onChange={event => setCreateNotes(event.target.value)} /></Field>
      <Field label={t`Container`}><select className="desk-input" value={createContainerId} onChange={event => setCreateContainerId(event.target.value)}><option value="">{t`All containers`}</option>{containers.data?.results.map(row => <option key={row.id} value={row.id}>{row.label}</option>)}</select></Field>
      {discipline ? <Field label={t`Count visibility`}><select className="desk-input" value={blind} onChange={event => setBlind(event.target.value)}><option value="">{t`Use makerspace policy`}</option><option value="true">{t`Blind (hide expected quantities)`}</option><option value="false">{t`Show expected quantities`}</option></select></Field> : null}
      <ErrorText message={createError || containers.error?.message} /></div>
    </Modal>
    {shelfChecks ? <DetailDrawer open={checksOpen} onClose={() => setChecksOpen(false)} title={t`Check shelves`}><ShelfChecksPanel makerspaceId={makerspace.id} /></DetailDrawer> : null}
    {discipline && canConfigure ? <DetailDrawer open={policyOpen} onClose={() => setPolicyOpen(false)} title={t`Count policy and schedule`}><StocktakeDiscipline makerspaceId={makerspace.id} /></DetailDrawer> : null}
    <ConfirmDialog open={applyTarget !== null} title={selected?.lines ? plural(ph({ adjustmentCount: selected.lines.filter(line => line.variance_quantity != null && line.variance_quantity !== 0).length }), { one: "Apply # adjustment?", other: "Apply # adjustments?" }) : t`Apply adjustments?`} message={t`Inventory numbers will change to match this approved count. This can't be undone here; a later count corrects any mistake.`} confirmLabel={t`Apply adjustments`} pending={action.isPending} error={action.error} onCancel={() => { action.reset(); setApplyTarget(null); }} onConfirm={() => { if (applyTarget) action.mutate(`/admin/stocktakes/${applyTarget}/apply-adjustments`); }} />
    <Modal open={skippedLines.length > 0} onClose={() => setSkippedLines([])} title={t`Skipped stocktake lines`}>
      <ul className="grid gap-2">{skippedLines.map(line => <li key={line.line_id}>{t`Line ${ph({ lineId: line.line_id })}`}. {line.reason}</li>)}</ul>
    </Modal>
    <ConfirmDialog open={cancelTarget !== null} title={t`Cancel this count?`} message={t`Nothing on the shelves or in the inventory changes. The count stays in the Cancelled list.`} confirmLabel={t`Cancel count`} cancelLabel={t`Keep counting`} tone="danger" pending={action.isPending} error={action.error} onCancel={() => { action.reset(); setCancelTarget(null); }} onConfirm={() => { if (cancelTarget) action.mutate(`/admin/stocktakes/${cancelTarget}/cancel`); }} />
    {applyTarget === null && cancelTarget === null ? <ErrorText message={actionError} /> : null}
  </>;
  if (openId) return <><DetailLayout title={selected?.notes || t`Stocktake session`} back={{ label: t`All counts`, onClick: close }}
    identity={{ kind: "icon", icon: "Circle", tone: "accent" }} status={selected ? <StatusPill label={stocktakeStatusLabel(selected.status)} /> : undefined}
    meta={selected ? [`#${selected.id}`, selected.started_at ? <><Trans>Started <RelativeTime date={selected.started_at} inline /></Trans></> : "", selected.blind ? t`Blind count` : t`Expected shown`] : undefined}
    state={inventoryQueryState(session, "this count")} actions={{ primary: selected ? nextAction(selected) : undefined, overflow: selected ? cancelAction(selected) : undefined }}
    main={<CountSection makerspace={makerspace} stocktakeId={openId} readOnly={selected ? !canCount(selected.status) : undefined} />} />{detail}</>;
  return <><QueryErrors queries={[containers, schedules]} />{<ListLayout header={{ title: t`Stocktake`, subtitle: t`Count what's on the shelves and fix the numbers.`, primary: add,
    overflow: [...(shelfChecks ? [{ label: t`Check shelves`, onClick: () => setChecksOpen(true) }] : []), ...(discipline && canConfigure ? [{ label: t`Count policy and schedule`, onClick: () => setPolicyOpen(true) }] : [])] }}
    callout={dueSchedule ? { size: "banner", tone: "warn", lead: t`${ph({ dueScheduleName: dueSchedule.name })} is due.`, body: t`Start a count to check the shelves.`, action: { label: t`Start it`, onClick: () => { setCreateNotes(dueSchedule.name); setCreateOpen(true); } } } : undefined}
    state={inventoryQueryState(stocktakes, "stocktake sessions")} isEmpty={!stocktakes.results.length} filtered={Boolean(list.values.status)}
    empty={{ message: t`No counts yet. Start a count to check the shelves against the system.`, action: add }}
    filteredEmpty={{ message: list.values.status === "completed" ? t`Nothing waiting for approval.` : t`No counts in this stage.`, action: { label: t`Clear filters`, href: href("") } }}
    tabs={["", "draft", "counting", "completed", "approved", "applied", "cancelled"].map(key => ({ key, label: ({ "": t`All`, draft: t`Draft`, counting: t`Counting`, completed: t`Needs approval`, approved: t`Ready to apply`, applied: t`Applied`, cancelled: t`Cancelled` } as Record<string, string>)[key], href: href(key) }))} activeTab={list.values.status}
    body={{ kind: "rows", rows: stocktakes.results.map(row => <ListRow key={row.id} title={row.notes || t`Count of ${ph({ label: containers.data?.results.find(container => container.id === row.container)?.label ?? t`all containers` })}`}
      identity={{ kind: "icon", icon: "Circle", tone: "accent" }} meta={<>#{row.id} · {row.container ? containers.data?.results.find(container => container.id === row.container)?.label : t`All containers`}{row.started_at ? <>{" · "}<Trans>Started <RelativeTime date={row.started_at} inline /></Trans></> : null}{row.lines ? ` · ${plural(ph({ linesCount: row.lines.length }), { one: "# line counted", other: "# lines counted" })}` : ""}</>}
      onClick={() => setParams(current => { current.set("session", String(row.id)); return current; })}
      right={<div className="flex items-center gap-3"><StatusPill label={stocktakeStatusLabel(row.status)} />
        {(() => { const next = canCount(row.status) ? undefined : nextAction(row);
          return next ? <button className="desk-button-ghost" disabled={next.pending} onClick={event => { event.stopPropagation(); next.onClick(); }}>{next.label}</button>
            : <button className="desk-button-ghost" onClick={() => setParams(current => { current.set("session", String(row.id)); return current; })}>{canCount(row.status) ? t`Continue` : t`Open count`}</button>; })()}</div>} />) }}
    pagination={{ page: stocktakes.page, pageSize: stocktakes.pageSize, count: stocktakes.count, onChange: stocktakes.setPage, query: null }} detail={detail} />}</>;
}
function canCount(status: string) { return status === "draft" || status === "counting"; }
