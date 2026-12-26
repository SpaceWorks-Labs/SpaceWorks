import { ph, t } from "@lingui/core/macro";
import { UsageAttributionFields } from "./UsageAttributionFields";
import { instantOrText, unreadableDate } from "../../../../lib/format";
import { machineStatusLabel } from "./machineStatusLabel";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import type { MachineServiceRequest, PrinterPool } from "../../../../generated/api";
import { ErrorBlock, ListRow, StatusBadge, OverflowMenu, EmptyState, PagePager } from "../../../../components/ui";
import { ServiceConsoleSections, ServiceQueueTabs, serviceQueueStatusKeys, serviceStatusParam, type ServiceJobCounts } from "./ServiceConsoleSections";
import { staffRequest } from "../../../../lib/api";
import { keyed, sendOnce } from "../../eventProgramme/useOperationId";
import type { Paginated } from "../../../../lib/usePaginatedQuery";
import { useStepBackPage } from "../../../../lib/useStepBackPage";
import { useJobInvalidation } from "./machineJobsApi";
import { ServiceEtaLine } from "./ServiceEtaLine";
import type { Machine, MachineType, MeteringUnit } from "../../machinesApi";
import { useStaffGet } from "../shared";
import { blankServiceDraft } from "./serviceDrafts";
import { ManualUsageRows, type ManualUsageEntry } from "./ManualUsageRows";
import { ServiceQueueDialog } from "./ServiceQueueDialog";
import { manualUsageNumbers, UsageNumberBox } from "./manualUsageNumbers";
import { useSpaceCurrency } from "../../../../lib/useSpaceCurrency";
import type { ServiceActionName, ServiceDraft } from "./serviceDrafts";
import { poolUnits, unitLabels, usablePools } from "./servicePools";
import { LogoLoader } from "../../../../components/LogoLoader";
import { QuoteOnBoardLink } from "./QuoteOnBoardLink";

type Props = {
  visible?: boolean;
  makerspaceId: number;
  canManage: boolean;
  machineType: MachineType;
  machines: Machine[];
  pools: PrinterPool[];
  draft: ServiceDraft;
  setDraft: (update: (draft: ServiceDraft) => ServiceDraft) => void;
  /** Queue sub-tab to open first (`?job_status=` deep link). */
  queueStatus?: string;
  /** Manual-usage dialog state, lifted to the type page so its header can open it. */
  logging?: boolean;
  onLogging?: (open: boolean) => void;
  /** Decision 2138: quotes are made on the Queue board; the queue links there. */
  boardHref?: string;
};

const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

export function MachineServiceConsole({ makerspaceId, canManage, machineType, machines, pools, draft, setDraft, visible = true, queueStatus, logging: liftedLogging, onLogging: setLiftedLogging, boardHref }: Props) {
  const [ownLogging, setOwnLogging] = useState(false);
  const logging = liftedLogging ?? ownLogging;
  const setLogging = setLiftedLogging ?? setOwnLogging;
  const invalidate = useJobInvalidation(makerspaceId, machineType.id);
  const meteringUnit = (machineType.capability_config?.metering_unit ?? "count") as MeteringUnit;
  const unitLabel = unitLabels()[meteringUnit];
  const poolUnit = poolUnits[meteringUnit];
  // Filter by the stable machine-type ID, not the slug: slugs are not unique across the
  // global/tenant split, so a makerspace-local type sharing a built-in's slug would pull in
  // the other type's jobs and let a manager mutate them from the wrong section.
  const machineTypeFilter = `machine_type_id=${machineType.id}`;
  // Both lists are paged (24 a page, newest first, decision 2096); each page is its own cache entry.
  const [requestPage, setRequestPage] = useState(1);
  const [manualPage, setManualPage] = useState(1);
  // paged-lists-r1 F1: the status tab filters server-side and the tab counts come from the server, so a
  // tab and its count cover every page; a new tab starts again at page 1.
  const [queueTab, setQueueTab] = useState(serviceQueueStatusKeys.includes(queueStatus ?? "") ? queueStatus! : "active");
  const statusParam = serviceStatusParam(queueTab);
  const requests = useStaffGet<Paginated<MachineServiceRequest> & { counts?: ServiceJobCounts }>(
    ["machine-service-requests", makerspaceId, machineType.id, queueTab, requestPage],
    `/admin/makerspaces/${makerspaceId}/machine-service/requests?${machineTypeFilter}${statusParam ? `&status=${statusParam}` : ""}&counts=true&page=${requestPage}`,
    canManage,
  );
  const chooseQueueTab = (key: string) => { setQueueTab(key); setRequestPage(1); };
  const manualUsage = useStaffGet<Paginated<ManualUsageEntry>>(
    ["machine-service-manual", makerspaceId, machineType.id, manualPage],
    `/admin/makerspaces/${makerspaceId}/machine-service/typed-manual-usage?${machineTypeFilter}&page=${manualPage}`,
    canManage,
  );
  const leavingRequests = useStepBackPage(requests, requestPage, setRequestPage);
  const leavingManual = useStepBackPage(manualUsage, manualPage, setManualPage);
  const closeAction = () => setDraft(current => ({ ...current, action: null }));
  const manualPools = usablePools(pools, poolUnit, draft.manual.machine_id, machines, makerspaceId);

  const currency = useSpaceCurrency(makerspaceId, canManage && visible !== false && Boolean(draft.manual.price)).currency;
  const numbers = manualUsageNumbers(draft.manual, currency, Boolean(poolUnit));

  const submitManual = useMutation({
    // money-once: the same entry after a lost answer keeps its key, so material and price are booked once.
    mutationFn: () => {
      const body = {
        machine_id: Number(draft.manual.machine_id),
        member: draft.manual.member ? Number(draft.manual.member) : undefined,
        started_at: draft.manual.started_at ? instantOrText(draft.manual.started_at) : undefined,
        consumable_pool_id: poolUnit && draft.manual.consumable_pool_id ? Number(draft.manual.consumable_pool_id) : null,
        duration_minutes: numbers.minutes,
        price: numbers.price,
        quantity: numbers.quantity,
        metering_unit: meteringUnit,
        outcome: draft.manual.outcome,
        percent_complete: numbers.percent,
        reason: draft.manual.reason || undefined,
        note: draft.manual.note || undefined,
      };
      return sendOnce(`machine-usage:${makerspaceId}`, body, key => staffRequest(`/admin/makerspaces/${makerspaceId}/machine-service/typed-manual-usage`,
        { method: "POST", body: JSON.stringify(body), ...keyed(key) }));
    },
    onError: () => { void invalidate([], Number(draft.manual.machine_id) || undefined); },
    onSuccess: () => {
      setDraft((current) => ({ ...current, manual: blankServiceDraft().manual }));
      setLogging(false);
      setManualPage(1);
      void invalidate([], Number(draft.manual.machine_id) || undefined);
    },
  });
  if (!canManage || !visible) return null;
  return (
    <div className="grid gap-4">
      <ServiceConsoleSections queue={<Subsection title={t`Service queue`}>
        <p className="mb-3 text-sm text-muted">
          {t`This type is metered in ${unitLabel}. `}{poolUnit ? t`Choose a machine before selecting its consumable pool.` : t`Minutes-based services do not use consumable pools.`} <QuoteOnBoardLink href={boardHref} />
        </p>
        <ServiceQueueTabs rows={requests.data?.results} status={queueTab} onStatusChange={chooseQueueTab} counts={requests.data?.counts}>{visible => <div className="grid gap-3">
          {visible?.map((request) => (
            <ListRow key={request.id} title={request.title} identity={{ kind: "avatar", name: request.requester_name || t`Member`, seed: String(request.id) }}
                meta={<> {t`${ph({ requesterName: request.requester_name })} · Planned ${ph({ plannedQuantity: request.planned_quantity ?? "0" })} ${unitLabel} · actual ${ph({ actualConsumedQuantity: request.actual_consumed_quantity ?? "0" })} ${unitLabel}`}<ServiceEtaLine request={request} /></>}
                right={<div className="flex flex-wrap items-center gap-2"><StatusBadge status={request.status} label={machineStatusLabel(request.status)} /><ServiceActions request={request} onAction={name => setDraft(current => ({ ...current, action: { id: request.id, name, request } }))} /></div>} />
          )) ?? (requests.isError && !leavingRequests ? null : <LogoLoader label={t`Loading service queue...`} size={48} className="min-h-16 py-3" />)}
        </div>}</ServiceQueueTabs>
        <PagePager page={requestPage} setPage={setRequestPage} count={requests.data?.count} next={requests.data?.next} disabled={requests.isFetching} />
        <ServiceQueueDialog action={draft.action} rows={requests.data?.results} makerspaceId={makerspaceId} typeId={machineType.id} machines={machines}
          pools={machineId => usablePools(pools, poolUnit, machineId, machines, makerspaceId)} unitLabel={unitLabel} hasPool={!!poolUnit} printer={false} onClose={closeAction} />
      </Subsection>} manualForm={<ManualUsageForm numbers={numbers} draft={draft} setDraft={setDraft} machines={machines} pools={manualPools} unitLabel={unitLabel} hasPool={!!poolUnit} pending={submitManual.isPending} error={submitManual.error} onSubmit={() => submitManual.mutate()} />} manualRows={<div className="mt-3 grid gap-2">
          {manualUsage.data?.results.length === 0 ? <EmptyState message={t`No manual usage logged yet. Log the first entry.`} /> : null}<ManualUsageRows entries={manualUsage.data?.results ?? []} machines={machines} amount={entry => t`${ph({ quantity: entry.consumed_quantity })} ${unitLabel}`} />
          <PagePager page={manualPage} setPage={setManualPage} count={manualUsage.data?.count} next={manualUsage.data?.next} disabled={manualUsage.isFetching} /></div>} reports={undefined} logging={logging} onLogging={setLogging} />
      <ErrorBlock error={[leavingRequests ? null : requests.error, leavingManual ? null : manualUsage.error].find((item) => item instanceof Error)} />
    </div>
  );
}

function ServiceActions({ request, onAction }: { request: MachineServiceRequest; onAction: (name: ServiceActionName) => void }) {
  const cancel = { label: t`Cancel job`, tone: "danger" as const, onClick: () => onAction("cancel") };
  if (request.status === "pending") return <><button className="desk-button-success" onClick={() => onAction("accept")}>{t`Accept`}</button><OverflowMenu actions={[{ label: t`Reject`, tone: "danger", onClick: () => onAction("reject") }, cancel]} /></>;
  if (request.status === "accepted") return <><button className="desk-button-primary" onClick={() => onAction("start")}>{t`Start`}</button><OverflowMenu actions={[cancel]} /></>;
  if (request.status === "in_progress") return <><button className="desk-button-success" onClick={() => onAction("complete")}>{t`Complete`}</button><OverflowMenu actions={[{ label: t`Fail`, tone: "danger", onClick: () => onAction("fail") }, cancel]} /></>;
  return request.status === "completed" ? <button className="desk-button-success" onClick={() => onAction("collect")}>{t`Collect`}</button> : null;
}

function ManualUsageForm({ draft, setDraft, machines, pools, unitLabel, hasPool, pending, numbers: { problems, ready }, onSubmit, error }: { draft: ServiceDraft; setDraft: Props["setDraft"]; machines: Machine[]; pools: PrinterPool[]; unitLabel: string; hasPool: boolean; pending: boolean; numbers: ReturnType<typeof manualUsageNumbers>; onSubmit: () => void; error?: unknown }) {
  const manual = draft.manual;
  const update = (patch: Partial<typeof manual>) => setDraft((current) => ({ ...current, manual: { ...current.manual, ...patch } }));
  return <div className="grid gap-2 sm:grid-cols-2"><select aria-label={t`Manual usage machine`} className={`desk-input ${focusRing}`} value={manual.machine_id} onChange={(event) => update({ machine_id: event.target.value, consumable_pool_id: "" })}><option value="">{t`Machine`}</option>{machines.map((machine) => <option key={machine.id} value={machine.id}>{machine.name}</option>)}</select>{hasPool ? <select aria-label={t`Manual usage pool`} className={`desk-input ${focusRing}`} value={manual.consumable_pool_id} onChange={(event) => update({ consumable_pool_id: event.target.value })}><option value="">{t`No pool`}</option>{pools.map((pool) => <option key={pool.id} value={pool.id}>{pool.material} {pool.color}</option>)}</select> : null}<UsageNumberBox label={t`Manual usage minutes`} className={`desk-input ${focusRing}`} placeholder={t`Minutes`} value={manual.duration_minutes} problem={problems.minutes} onChange={(text) => update({ duration_minutes: text })} />{hasPool ? <UsageNumberBox label={t`Manual usage ${unitLabel}`} className={`desk-input ${focusRing}`} placeholder={unitLabel} value={manual.quantity} problem={problems.quantity} onChange={(text) => update({ quantity: text })} /> : null}<select aria-label={t`Manual usage outcome`} className={`desk-input ${focusRing}`} value={manual.outcome} onChange={(event) => update({ outcome: event.target.value })}><option value="success">{t`Success`}</option><option value="failed">{t`Failed`}</option></select>{manual.outcome === "failed" ? <input aria-label={t`Failure reason`} className={`desk-input ${focusRing}`} placeholder={t`Failure reason`} value={manual.reason} onChange={(event) => update({ reason: event.target.value })} /> : null}<UsageAttributionFields machineId={Number(manual.machine_id)} member={manual.member ?? ""} startedAt={manual.started_at ?? ""} onChange={update} /><label className="grid gap-1 text-sm">{t`Price (optional)`}<UsageNumberBox label={t`Price (optional)`} value={manual.price ?? ""} problem={problems.price} onChange={(text) => update({ price: text })} /></label><input aria-label={t`Manual usage note`} className={`desk-input ${focusRing}`} placeholder={t`Note`} value={manual.note} onChange={(event) => update({ note: event.target.value })} /><button className="desk-button-primary sm:col-span-2 sm:justify-self-end" disabled={!manual.machine_id || !ready || unreadableDate(manual.started_at ?? "") || pending} onClick={onSubmit}>{pending ? t`Logging…` : t`Log usage`}</button><div className="sm:col-span-2"><ErrorBlock error={error} /></div></div>;
}

function Subsection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section><h4 className="title-section mb-2">{title}</h4>{children}</section>;
}
