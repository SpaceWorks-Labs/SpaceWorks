import { ph, t } from "@lingui/core/macro";
import { UsageAttributionFields } from "./UsageAttributionFields";
import { instantOrText, unreadableDate } from "../../../../lib/format";
import { machineStatusLabel } from "./machineStatusLabel";
import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import type { MachineServiceRequest, PrinterPool, PrinterServiceReport } from "../../../../generated/api";
import { ErrorBlock, ListRow, StatusBadge, OverflowMenu, EmptyState, PagePager } from "../../../../components/ui";
import { ServiceConsoleSections, ServiceQueueTabs, serviceQueueStatusKeys, serviceStatusParam, type ServiceJobCounts } from "./ServiceConsoleSections";
import { staffRequest } from "../../../../lib/api";
import { keyed, sendOnce } from "../../eventProgramme/useOperationId";
import { isUnitLimited } from "../../../../lib/api/errors";
import type { Paginated } from "../../../../lib/usePaginatedQuery";
import { useStepBackPage } from "../../../../lib/useStepBackPage";
import { useJobInvalidation } from "./machineJobsApi";
import { ServiceEtaLine } from "./ServiceEtaLine";
import type { Machine, MachineType } from "../../machinesApi";
import { useStaffGet } from "../shared";
import { blankServiceDraft } from "./serviceDrafts";
import { ManualUsageRows, type ManualUsageEntry } from "./ManualUsageRows";
import { ServiceQueueDialog } from "./ServiceQueueDialog";
import { manualUsageNumbers, UsageNumberBox } from "./manualUsageNumbers";
import { useSpaceCurrency } from "../../../../lib/useSpaceCurrency";
import type { ServiceActionName, ServiceDraft } from "./serviceDrafts";
import { unitLabels, usablePools } from "./servicePools";
import { LogoLoader } from "../../../../components/LogoLoader";
import { PublicPrinterQueueSetup } from "./PublicPrinterQueueSetup";
import { QuoteOnBoardLink } from "./QuoteOnBoardLink";

type Props = {
  visible?: boolean;
  makerspaceId: number;
  canManage: boolean;
  printingEnabled: boolean;
  reportsEnabled?: boolean;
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
// Mirrors backend `printer_capabilities.PRINTER_SLUG`.
const PRINTER_SLUG = "3d_printer";

export function PrinterServiceConsole({ makerspaceId, canManage, printingEnabled, reportsEnabled = true, machineType, machines, pools, draft, setDraft, visible = true, queueStatus, logging: liftedLogging, onLogging: setLiftedLogging, boardHref }: Props) {
  const [ownLogging, setOwnLogging] = useState(false);
  const logging = liftedLogging ?? ownLogging;
  const setLogging = setLiftedLogging ?? setOwnLogging;
  const invalidate = useJobInvalidation(makerspaceId, machineType.id);
  // Filter by the stable machine-type ID, not the slug: slugs are not unique across the
  // global/tenant split, so a makerspace-local type sharing a built-in's slug would pull in
  // the other type's jobs and let a manager mutate them from the wrong section.
  const typeFilter = `machine_type_id=${machineType.id}`;
  // Both lists are paged (24 a page, newest first, decision 2096); each page is its own cache entry.
  const [requestPage, setRequestPage] = useState(1);
  const [manualPage, setManualPage] = useState(1);
  // paged-lists-r1 F1: the status tab filters server-side and the tab counts come from the server, so a
  // tab and its count cover every page; a new tab starts again at page 1.
  const [queueTab, setQueueTab] = useState(serviceQueueStatusKeys.includes(queueStatus ?? "") ? queueStatus! : "active");
  const statusParam = serviceStatusParam(queueTab);
  const requests = useStaffGet<Paginated<MachineServiceRequest> & { counts?: ServiceJobCounts }>(
    ["machine-service-requests", makerspaceId, machineType.id, queueTab, requestPage],
    `/admin/makerspaces/${makerspaceId}/machine-service/requests?${typeFilter}${statusParam ? `&status=${statusParam}` : ""}&counts=true&page=${requestPage}`,
    canManage && printingEnabled,
  );
  const chooseQueueTab = (key: string) => { setQueueTab(key); setRequestPage(1); };
  const manualUsage = useStaffGet<Paginated<ManualUsageEntry>>(
    ["machine-service-manual", makerspaceId, machineType.id, manualPage],
    `/admin/makerspaces/${makerspaceId}/machine-service/typed-manual-usage?${typeFilter}&page=${manualPage}`,
    canManage,
  );
  const report = useStaffGet<PrinterServiceReport>(
    ["printer-service-report", makerspaceId, machineType.id],
    // The REPORT endpoint is a different contract: it discriminates on the `machine_type`
    // SLUG to decide whether to emit `printer_metrics`. Sending the id instead silently
    // returns the generic report, and the render below dereferences `printer_metrics`, so
    // the whole Machines panel dies in its error boundary. This console only ever mounts
    // for the global built-in printer, so the literal slug is exactly right here.
    `/admin/makerspace/${makerspaceId}/machine-service-report?machine_type=${PRINTER_SLUG}`,
    canManage && printingEnabled && reportsEnabled,
  );
  const printerUsage = useMemo(
    () => (manualUsage.data?.results ?? []).filter((entry) => entry.metering_unit === "weight"),
    [manualUsage.data],
  );
  const leavingRequests = useStepBackPage(requests, requestPage, setRequestPage);
  const leavingManual = useStepBackPage(manualUsage, manualPage, setManualPage);
  // The report's figures cover every unit, so the server refuses it to staff limited to one (decision 2219).
  const reportRefused = isUnitLimited(report.error);
  const closeAction = () => setDraft(current => ({ ...current, action: null }));
  const manualPools = usablePools(pools, "grams", draft.manual.machine_id, machines, makerspaceId);

  const currency = useSpaceCurrency(makerspaceId, canManage && visible !== false && Boolean(draft.manual.price)).currency;
  const numbers = manualUsageNumbers(draft.manual, currency);

  const submitManual = useMutation({
    // money-once: the same entry after a lost answer keeps its key, so material and price are booked once.
    mutationFn: () => {
      const body = {
        machine_id: Number(draft.manual.machine_id),
        member: draft.manual.member ? Number(draft.manual.member) : undefined,
        started_at: draft.manual.started_at ? instantOrText(draft.manual.started_at) : undefined,
        consumable_pool_id: draft.manual.consumable_pool_id ? Number(draft.manual.consumable_pool_id) : null,
        duration_minutes: numbers.minutes,
        price: numbers.price,
        grams: numbers.quantity,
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
      <ServiceConsoleSections queue={printingEnabled ? (<Subsection title={t`3D-printer queue`}>
          {machineType.can_create_machine === true ? <PublicPrinterQueueSetup makerspaceId={makerspaceId} /> : null}
          <p className="mb-3 text-sm text-muted">{t`Accept jobs, reserve filament, start work, reconcile actual grams, then complete, fail, collect, or reprint.`} <QuoteOnBoardLink href={boardHref} /></p>
          <ServiceQueueTabs rows={requests.data?.results} status={queueTab} onStatusChange={chooseQueueTab} counts={requests.data?.counts}>{visible => <div className="grid gap-3">
            {visible?.map((request) => (
              <ListRow key={request.id} title={request.title} identity={{ kind: "avatar", name: request.requester_name || t`Member`, seed: String(request.id) }}
                meta={<> {t`${ph({ requesterName: request.requester_name })} · Planned ${ph({ plannedGrams: request.planned_grams })} g · actual ${ph({ actualConsumedQuantity: request.actual_consumed_quantity ?? "0" })} g`}<ServiceEtaLine request={request} /></>}
                right={<div className="flex flex-wrap items-center gap-2"><StatusBadge status={request.status} label={machineStatusLabel(request.status)} /><ServiceActions request={request} onAction={name => setDraft(current => ({ ...current, action: { id: request.id, name, request } }))} /></div>} />
            )) ?? (requests.isError && !leavingRequests ? null : <LogoLoader label={t`Loading printer queue…`} size={48} className="min-h-16 py-3" />)}
          </div>}</ServiceQueueTabs>
          <PagePager page={requestPage} setPage={setRequestPage} count={requests.data?.count} next={requests.data?.next} disabled={requests.isFetching} />
          <ServiceQueueDialog action={draft.action} rows={requests.data?.results} makerspaceId={makerspaceId} typeId={machineType.id} machines={machines}
            pools={machineId => usablePools(pools, "grams", machineId, machines, makerspaceId)} unitLabel={unitLabels().weight} hasPool printer onClose={closeAction} />
        </Subsection>) : undefined} manualForm={<ManualUsageForm numbers={numbers} draft={draft} setDraft={setDraft} printers={machines} pools={manualPools} pending={submitManual.isPending} error={submitManual.error} onSubmit={() => submitManual.mutate()} />} manualRows={<div className="mt-3 grid gap-2">{manualUsage.data && !printerUsage.length ? <EmptyState message={t`No manual usage logged yet. Log the first entry.`} /> : null}<ManualUsageRows entries={printerUsage} machines={machines} amount={entry => t`${ph({ grams: entry.consumed_grams })} g`} />
          <PagePager page={manualPage} setPage={setManualPage} count={manualUsage.data?.count} next={manualUsage.data?.next} disabled={manualUsage.isFetching} /></div>} reports={printingEnabled && reportsEnabled ? (<Subsection title={t`Printer reports`}>
          {reportRefused ? <p className="text-sm text-muted">{t`This report covers the whole space, and your access is limited to part of it. Ask a manager of the whole space.`}</p> : null}
          <div className="grid gap-2 md:grid-cols-2">
            {report.data?.printer_metrics.map((metric) => <p className="rounded-md border border-line p-3 text-sm" key={`${metric.makerspace_id ?? makerspaceId}:${metric.machine_id}`}><strong>{metric.machine_name}</strong><span className="mt-1 block text-xs text-muted">{t`${ph({ completedHours: metric.completed_hours })}h complete - ${ph({ failedPartialHours: metric.failed_partial_hours })}h failed - ${ph({ manualHours: metric.manual_hours })}h manual - ${ph({ consumedGrams: metric.consumed_grams })}g used`}</span></p>)}
            {report.data && report.data.printer_metrics.length === 0 ? <p className="text-sm text-muted">{t`No completed printer activity yet.`}</p> : null}
          </div>
        </Subsection>) : undefined} logging={logging} onLogging={setLogging} />
      <ErrorBlock error={[leavingRequests ? null : requests.error, leavingManual ? null : manualUsage.error, reportRefused ? null : report.error].find((item) => item instanceof Error)} />
    </div>
  );
}

function ServiceActions({ request, onAction }: { request: MachineServiceRequest; onAction: (name: ServiceActionName) => void }) {
  const cancel = { label: t`Cancel job`, tone: "danger" as const, onClick: () => onAction("cancel") };
  if (request.status === "pending") return <><button className="desk-button-success" onClick={() => onAction("accept")}>{t`Accept`}</button><OverflowMenu actions={[{ label: t`Reject`, tone: "danger", onClick: () => onAction("reject") }, cancel]} /></>;
  if (request.status === "accepted") return <><button className="desk-button-primary" onClick={() => onAction("start")}>{t`Start`}</button><OverflowMenu actions={[cancel]} /></>;
  if (request.status === "in_progress") return <><button className="desk-button-success" onClick={() => onAction("complete")}>{t`Complete`}</button><OverflowMenu actions={[{ label: t`Fail`, tone: "danger", onClick: () => onAction("fail") }, cancel]} /></>;
  if (request.status === "completed") return <button className="desk-button-success" onClick={() => onAction("collect")}>{t`Collect`}</button>;
  return request.status === "failed" ? <button className="desk-button-warn" onClick={() => onAction("reprint")}>{t`Reprint`}</button> : null;
}

function ManualUsageForm({ draft, setDraft, printers, pools, pending, numbers: { problems, ready }, onSubmit, error }: { draft: ServiceDraft; setDraft: Props["setDraft"]; printers: Machine[]; pools: PrinterPool[]; pending: boolean; numbers: ReturnType<typeof manualUsageNumbers>; onSubmit: () => void; error?: unknown }) {
  const manual = draft.manual;
  const update = (patch: Partial<typeof manual>) => setDraft((current) => ({ ...current, manual: { ...current.manual, ...patch } }));
  return <div className="grid gap-2 sm:grid-cols-2"><select aria-label={t`Manual usage printer`} className={`desk-input ${focusRing}`} value={manual.machine_id} onChange={(event) => update({ machine_id: event.target.value, consumable_pool_id: "" })}><option value="">{t`Printer`}</option>{printers.map((machine) => <option value={machine.id} key={machine.id}>{machine.name}</option>)}</select><select aria-label={t`Manual usage pool`} className={`desk-input ${focusRing}`} value={manual.consumable_pool_id} onChange={(event) => update({ consumable_pool_id: event.target.value })}><option value="">{t`No pool`}</option>{pools.map((pool) => <option value={pool.id} key={pool.id}>{pool.material} {pool.color}</option>)}</select><UsageNumberBox label={t`Manual usage minutes`} className={`desk-input ${focusRing}`} placeholder={t`Minutes`} value={manual.duration_minutes} problem={problems.minutes} onChange={(text) => update({ duration_minutes: text })} /><UsageNumberBox label={t`Manual usage grams`} className={`desk-input ${focusRing}`} placeholder={t`Grams`} value={manual.quantity} problem={problems.quantity} onChange={(text) => update({ quantity: text })} /><select aria-label={t`Manual usage outcome`} className={`desk-input ${focusRing}`} value={manual.outcome} onChange={(event) => update({ outcome: event.target.value })}><option value="success">{t`Success`}</option><option value="failed">{t`Failed`}</option></select>{manual.outcome === "failed" ? <><UsageNumberBox label={t`Percent complete`} className={`desk-input ${focusRing}`} placeholder={t`Percent complete`} value={manual.percent_complete} problem={problems.percent} onChange={(text) => update({ percent_complete: text })} /><input aria-label={t`Failure reason`} className={`desk-input ${focusRing}`} placeholder={t`Failure reason`} value={manual.reason} onChange={(event) => update({ reason: event.target.value })} /></> : null}<UsageAttributionFields machineId={Number(manual.machine_id)} member={manual.member ?? ""} startedAt={manual.started_at ?? ""} onChange={update} /><label className="grid gap-1 text-sm">{t`Price (optional)`}<UsageNumberBox label={t`Price (optional)`} value={manual.price ?? ""} problem={problems.price} onChange={(text) => update({ price: text })} /></label><input aria-label={t`Manual usage note`} className={`desk-input ${focusRing}`} placeholder={t`Note`} value={manual.note} onChange={(event) => update({ note: event.target.value })} /><button className="desk-button-primary sm:col-span-2 sm:justify-self-end" disabled={!manual.machine_id || !ready || unreadableDate(manual.started_at ?? "") || pending} onClick={onSubmit}>{pending ? t`Logging…` : t`Log usage`}</button><div className="sm:col-span-2"><ErrorBlock error={error} /></div></div>;
}

function Subsection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section><h4 className="title-section mb-2">{title}</h4>{children}</section>;
}
