import { ph, t } from "@lingui/core/macro";
import { UsageAttributionFields } from "./UsageAttributionFields";
import { machineStatusLabel } from "./machineStatusLabel";
import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import type { MachineServiceRequest, PrinterPool, PrinterServiceReport, TypedManualUsageResponse } from "../../../../generated/api";
import { ErrorBlock, ListRow, StatusBadge, OverflowMenu, Modal, EmptyState, PagePager } from "../../../../components/ui";
import { ServiceConsoleSections, ServiceQueueTabs, serviceQueueStatusKeys, serviceStatusParam, type ServiceJobCounts } from "./ServiceConsoleSections";
import { staffRequest } from "../../../../lib/api";
import type { Paginated } from "../../../../lib/usePaginatedQuery";
import { useJobInvalidation } from "./machineJobsApi";
import { CancelNotice, ServiceEtaLine } from "./ServiceEtaLine";
import type { Machine, MachineType } from "../../machinesApi";
import { useStaffGet } from "../shared";
import { blankServiceDraft, clearedActionDraft, serviceActionLabel } from "./serviceDrafts";
import { cancelBody, openAction } from "./cancelEstimate";
import type { ServiceActionName, ServiceDraft } from "./serviceDrafts";
import { usablePools } from "./servicePools";
import { LogoLoader } from "../../../../components/LogoLoader";
import { PublicPrinterQueueSetup } from "./PublicPrinterQueueSetup";
import { useJobSubmissionKey } from "../../../machine-jobs/useJobSubmissionKey";
import { ServiceOutcomeFields, outcomeExtras } from "./ServiceOutcomeFields";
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
  const reprint = useJobSubmissionKey();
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
  const manualUsage = useStaffGet<Paginated<TypedManualUsageResponse>>(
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
  const actionPools = usablePools(pools, "grams", draft.actionValues.machine_id, machines, makerspaceId);
  const manualPools = usablePools(pools, "grams", draft.manual.machine_id, machines, makerspaceId);

  const submitManual = useMutation({
    mutationFn: () => staffRequest(`/admin/makerspaces/${makerspaceId}/machine-service/typed-manual-usage`, {
      method: "POST",
      body: JSON.stringify({
        machine_id: Number(draft.manual.machine_id),
        member: draft.manual.member ? Number(draft.manual.member) : undefined,
        started_at: draft.manual.started_at ? new Date(draft.manual.started_at).toISOString() : undefined,
        consumable_pool_id: draft.manual.consumable_pool_id ? Number(draft.manual.consumable_pool_id) : null,
        duration_minutes: Number(draft.manual.duration_minutes),
        price: draft.manual.price || undefined,
        grams: draft.manual.quantity || undefined,
        outcome: draft.manual.outcome,
        percent_complete: Number(draft.manual.percent_complete),
        reason: draft.manual.reason || undefined,
        note: draft.manual.note || undefined,
      }),
    }),
    onSuccess: () => {
      setDraft((current) => ({ ...current, manual: blankServiceDraft().manual }));
      setLogging(false);
      setManualPage(1);
      void invalidate([], Number(draft.manual.machine_id) || undefined);
    },
  });
  const runAction = useMutation({
    mutationFn: () => {
      if (!draft.action) throw new Error(t`Choose an action.`);
      return staffRequest<MachineServiceRequest>(`/admin/machine-service/requests/${draft.action.id}/${draft.action.name}`, {
        method: "POST",
        body: JSON.stringify(actionBody(draft.action.name, draft.actionValues)),
        ...(draft.action.name === "reprint" ? {
          headers: { "Idempotency-Key": reprint.keyFor(String(makerspaceId), draft.action.id) },
        } : {}),
      });
    },
    onSuccess: (job) => {
      if (draft.action?.name === "reprint") reprint.reset();
      const previous = requests.data?.results.find(row => row.id === job.id)?.assigned_machine?.id;
      setDraft(clearedActionDraft);
      void invalidate([job], previous);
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
                right={<div className="flex flex-wrap items-center gap-2"><StatusBadge status={request.status} label={machineStatusLabel(request.status)} /><ServiceActions request={request} onAction={name => setDraft(current => openAction(current, request, name))} /></div>} />
            )) ?? (requests.isError ? null : <LogoLoader label={t`Loading printer queue…`} size={48} className="min-h-16 py-3" />)}
          </div>}</ServiceQueueTabs>
          <PagePager page={requestPage} setPage={setRequestPage} count={requests.data?.count} next={requests.data?.next} disabled={requests.isFetching} />
          {draft.action ? <Modal open title={serviceActionLabel(draft.action.name)} onClose={() => setDraft(current => ({ ...current, action: null }))}><ActionForm action={draft.action.name} values={draft.actionValues} setValues={(actionValues) => setDraft((current) => ({ ...current, actionValues }))} printers={machines} pools={actionPools} pending={runAction.isPending} onCancel={() => setDraft((current) => ({ ...current, action: null }))} onSubmit={() => runAction.mutate()} /><ErrorBlock error={runAction.error} /></Modal> : null}
        </Subsection>) : undefined} manualForm={<ManualUsageForm draft={draft} setDraft={setDraft} printers={machines} pools={manualPools} pending={submitManual.isPending} error={submitManual.error} onSubmit={() => submitManual.mutate()} />} manualRows={<div className="mt-3 grid gap-2">{manualUsage.data && !printerUsage.length ? <EmptyState message={t`No manual usage logged yet. Log the first entry.`} /> : null}{printerUsage.map(entry => <ListRow key={entry.id} title={`${entry.duration_minutes} min`} meta={<>{entry.consumed_grams} g{entry.outcome === "failed" ? ` · ${entry.percent_complete}%` : ""}</>} right={<StatusBadge status={entry.outcome} label={machineStatusLabel(entry.outcome)} />} />)}
          <PagePager page={manualPage} setPage={setManualPage} count={manualUsage.data?.count} next={manualUsage.data?.next} disabled={manualUsage.isFetching} /></div>} reports={printingEnabled && reportsEnabled ? (<Subsection title={t`Printer reports`}>
          <div className="grid gap-2 md:grid-cols-2">
            {report.data?.printer_metrics.map((metric) => <p className="rounded-md border border-line p-3 text-sm" key={`${metric.makerspace_id ?? makerspaceId}:${metric.machine_id}`}><strong>{metric.machine_name}</strong><span className="mt-1 block text-xs text-muted">{t`${ph({ completedHours: metric.completed_hours })}h complete - ${ph({ failedPartialHours: metric.failed_partial_hours })}h failed - ${ph({ manualHours: metric.manual_hours })}h manual - ${ph({ consumedGrams: metric.consumed_grams })}g used`}</span></p>)}
            {report.data && report.data.printer_metrics.length === 0 ? <p className="text-sm text-muted">{t`No completed printer activity yet.`}</p> : null}
          </div>
        </Subsection>) : undefined} logging={logging} onLogging={setLogging} />
      <ErrorBlock error={[requests.error, manualUsage.error, report.error, submitManual.error, runAction.error].find((item) => item instanceof Error)} />
    </div>
  );
}

function actionBody(action: ServiceActionName, values: ServiceDraft["actionValues"]) {
  if (action === "accept") return { estimated_minutes: Number(values.estimated_minutes), planned_grams: values.planned_quantity || undefined };
  if (action === "start") return { machine_id: values.machine_id ? Number(values.machine_id) : null, consumable_pool_id: values.consumable_pool_id ? Number(values.consumable_pool_id) : undefined, estimated_minutes: Number(values.estimated_minutes), planned_grams: values.planned_quantity || undefined };
  if (action === "complete") return { actual_minutes: Number(values.actual_minutes), actual_grams: values.actual_quantity || undefined, ...outcomeExtras(action, values) };
  if (action === "fail") return { actual_minutes: Number(values.actual_minutes), actual_grams: values.actual_quantity || undefined, percent_complete: Number(values.percent_complete), reason: values.reason, ...outcomeExtras(action, values) };
  if (action === "cancel") return cancelBody(values);
  return action === "reject" ? { reason: values.reason } : {};
}

function ServiceActions({ request, onAction }: { request: MachineServiceRequest; onAction: (name: ServiceActionName) => void }) {
  const cancel = { label: t`Cancel job`, tone: "danger" as const, onClick: () => onAction("cancel") };
  if (request.status === "pending") return <><button className="desk-button-success" onClick={() => onAction("accept")}>{t`Accept`}</button><OverflowMenu actions={[{ label: t`Reject`, tone: "danger", onClick: () => onAction("reject") }, cancel]} /></>;
  if (request.status === "accepted") return <><button className="desk-button-primary" onClick={() => onAction("start")}>{t`Start`}</button><OverflowMenu actions={[cancel]} /></>;
  if (request.status === "in_progress") return <><button className="desk-button-success" onClick={() => onAction("complete")}>{t`Complete`}</button><OverflowMenu actions={[{ label: t`Fail`, tone: "danger", onClick: () => onAction("fail") }, cancel]} /></>;
  if (request.status === "completed") return <button className="desk-button-success" onClick={() => onAction("collect")}>{t`Collect`}</button>;
  return request.status === "failed" ? <button className="desk-button-warn" onClick={() => onAction("reprint")}>{t`Reprint`}</button> : null;
}

function ActionForm({ action, values, setValues, printers, pools, pending, onCancel, onSubmit }: { action: ServiceActionName; values: ServiceDraft["actionValues"]; setValues: (values: ServiceDraft["actionValues"]) => void; printers: Machine[]; pools: PrinterPool[]; pending: boolean; onCancel: () => void; onSubmit: () => void }) {
  const input = (key: keyof typeof values, label: string) => <label className="eyebrow grid gap-1">{label}<input className={`desk-input ${focusRing}`} inputMode={key === "reason" ? undefined : "decimal"} value={values[key]} onChange={(event) => setValues({ ...values, [key]: event.target.value })} /></label>;
  return <div className="mt-3 rounded-md border border-accent bg-bg p-3"><h5 className="title-section">{serviceActionLabel(action)}</h5><div className="mt-2 grid gap-2 sm:grid-cols-2">{action === "start" ? <><select aria-label={t`Printer`} className={`desk-input ${focusRing}`} value={values.machine_id} onChange={(event) => setValues({ ...values, machine_id: event.target.value, consumable_pool_id: "" })}><option value="">{t`Printer`}</option>{printers.map((printer) => <option key={printer.id} value={printer.id}>{printer.name}</option>)}</select><select aria-label={t`Pool`} className={`desk-input ${focusRing}`} value={values.consumable_pool_id} onChange={(event) => setValues({ ...values, consumable_pool_id: event.target.value })}><option value="">{t`Pool`}</option>{pools.map((pool) => <option key={pool.id} value={pool.id}>{pool.material} {pool.color}</option>)}</select>{input("estimated_minutes", t`Estimated minutes`)}{input("planned_quantity", t`Planned grams`)}</> : null}{action === "accept" ? <>{input("estimated_minutes", t`Estimated minutes`)}{input("planned_quantity", t`Planned grams`)}</> : null}{action === "complete" || action === "fail" ? <div className="sm:col-span-2"><ServiceOutcomeFields action={action} values={values} setValues={setValues} unitLabel="g" hasPool /></div> : null}{action === "reject" ? input("reason", t`Reason`) : null}{action === "cancel" ? <><CancelNotice />{values.cancel_hold ? input("consumed_quantity", t`Material used so far (g, 0 to ${ph({ cancelHold: values.cancel_hold })})`) : null}{input("reason", t`Reason (optional)`)}</> : null}</div><div className="sticky bottom-0 -mx-3 -mb-3 mt-3 flex flex-wrap justify-end gap-2 rounded-b-md border-t border-line bg-bg p-3">{action === "cancel" ? <><button className="desk-button-danger" type="button" disabled={pending} onClick={onSubmit}>{pending ? t`Cancelling…` : t`Cancel job`}</button><button className="desk-button-ghost" type="button" onClick={onCancel}>{t`Keep job`}</button></> : <><button className={action === "reject" || action === "fail" ? "desk-button-danger" : "desk-button-success"} type="button" disabled={pending} onClick={onSubmit}>{pending ? t`Saving…` : serviceActionLabel(action)}</button><button className="desk-button-ghost" onClick={onCancel}>{t`Cancel`}</button></>}</div></div>;
}

function ManualUsageForm({ draft, setDraft, printers, pools, pending, onSubmit, error }: { draft: ServiceDraft; setDraft: Props["setDraft"]; printers: Machine[]; pools: PrinterPool[]; pending: boolean; onSubmit: () => void; error?: unknown }) {
  const manual = draft.manual;
  const update = (patch: Partial<typeof manual>) => setDraft((current) => ({ ...current, manual: { ...current.manual, ...patch } }));
  return <div className="grid gap-2 sm:grid-cols-2"><select aria-label={t`Manual usage printer`} className={`desk-input ${focusRing}`} value={manual.machine_id} onChange={(event) => update({ machine_id: event.target.value, consumable_pool_id: "" })}><option value="">{t`Printer`}</option>{printers.map((machine) => <option value={machine.id} key={machine.id}>{machine.name}</option>)}</select><select aria-label={t`Manual usage pool`} className={`desk-input ${focusRing}`} value={manual.consumable_pool_id} onChange={(event) => update({ consumable_pool_id: event.target.value })}><option value="">{t`No pool`}</option>{pools.map((pool) => <option value={pool.id} key={pool.id}>{pool.material} {pool.color}</option>)}</select><input aria-label={t`Manual usage minutes`} className={`desk-input ${focusRing}`} placeholder={t`Minutes`} type="number" value={manual.duration_minutes} onChange={(event) => update({ duration_minutes: event.target.value })} /><input aria-label={t`Manual usage grams`} className={`desk-input ${focusRing}`} placeholder={t`Grams`} type="number" value={manual.quantity} onChange={(event) => update({ quantity: event.target.value })} /><select aria-label={t`Manual usage outcome`} className={`desk-input ${focusRing}`} value={manual.outcome} onChange={(event) => update({ outcome: event.target.value })}><option value="success">{t`Success`}</option><option value="failed">{t`Failed`}</option></select>{manual.outcome === "failed" ? <><input aria-label={t`Percent complete`} className={`desk-input ${focusRing}`} placeholder={t`Percent complete`} type="number" value={manual.percent_complete} onChange={(event) => update({ percent_complete: event.target.value })} /><input aria-label={t`Failure reason`} className={`desk-input ${focusRing}`} placeholder={t`Failure reason`} value={manual.reason} onChange={(event) => update({ reason: event.target.value })} /></> : null}<UsageAttributionFields machineId={Number(manual.machine_id)} member={manual.member ?? ""} startedAt={manual.started_at ?? ""} onChange={update} /><label className="grid gap-1 text-sm">{t`Price (optional)`}<input className="desk-input" type="number" min="0" step="0.001" value={manual.price ?? ""} onChange={(event) => update({ price: event.target.value })} /></label><input aria-label={t`Manual usage note`} className={`desk-input ${focusRing}`} placeholder={t`Note`} value={manual.note} onChange={(event) => update({ note: event.target.value })} /><button className="desk-button-primary sm:col-span-2 sm:justify-self-end" disabled={!manual.machine_id || !manual.duration_minutes || pending} onClick={onSubmit}>{pending ? t`Logging…` : t`Log usage`}</button><div className="sm:col-span-2"><ErrorBlock error={error} /></div></div>;
}

function Subsection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section><h4 className="title-section mb-2">{title}</h4>{children}</section>;
}
