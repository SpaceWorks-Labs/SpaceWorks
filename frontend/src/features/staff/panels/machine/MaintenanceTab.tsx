import { ph, t } from "@lingui/core/macro";
import { MaintenanceFeedControl } from "./MaintenanceFeedControl";
import { useState } from "react";

import { EmptyState, ErrorBlock, ListRow, Modal, Pagination, RelativeTime } from "../../../../components/ui";
import { DateBox } from "../../../../components/ui/DateBox";
import { MaintenanceDocuments } from "./MaintenanceDocuments";
import { MaintenanceSchedules } from "./MaintenanceSchedules";
import { DowntimePanel, LockoutNotice } from "./DowntimePanel";
import { MachineWorkOrders } from "./workOrders/MachineWorkOrders";
import {
  MAINTENANCE_PAGE_SIZE,
  useLogMaintenance,
  useMaintenanceLogs,
  useMaintenanceSchedules,
  type LogInput,
  type MaintenanceSchedule,
} from "./maintenanceApi";
import { useSpaceCurrency } from "../../../../lib/useSpaceCurrency";
import { costBody, EMPTY_COST, MaintenanceCostInput, type CostValue } from "./MaintenanceCostInput";
import { LogoLoader } from "../../../../components/LogoLoader";
import { BoxArt } from "../../../../components/BoxSpinner";
import { instantOrText } from "../../../../lib/format";
import { formatMoney } from "../../../../lib/money";
import { isRetryable } from "../../../../lib/api/errors";
import { useStepBackPage } from "../../../../lib/useStepBackPage";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

type MaintenanceTabProps = {
  metersEnabled?: boolean;
  feedEnabled?: boolean;
  makerspaceId: number;
  machineId: number;
  canEdit: boolean;
  canOperate: boolean;
  enabled: boolean;
  retired: boolean;
};

export function MaintenanceTab({
  makerspaceId, machineId, canEdit, canOperate, enabled, retired, metersEnabled = false, feedEnabled = false,
}: MaintenanceTabProps) {
  const [completing, setCompleting] = useState<MaintenanceSchedule | null>(null);
  const [schedulePage, setSchedulePage] = useState(1);
  const [logPage, setLogPage] = useState(1);
  const schedules = useMaintenanceSchedules(makerspaceId, machineId, enabled, schedulePage);
  const logs = useMaintenanceLogs(makerspaceId, machineId, enabled, logPage);
  const leavingSchedules = useStepBackPage(schedules, schedulePage, setSchedulePage);
  const leavingLogs = useStepBackPage(logs, logPage, setLogPage);

  if (schedules.isLoading || logs.isLoading) {
    return (
      <LogoLoader label={t`Loading maintenance details`} size={48} className="min-h-40 py-3" />
    );
  }

  const queryError = (leavingSchedules ? null : schedules.error) ?? (leavingLogs ? null : logs.error);
  if (queryError instanceof Error) {
    return <ErrorBlock error={queryError} resource={t`maintenance`} onRetry={[schedules.error, logs.error].filter(Boolean).some(isRetryable) ? () => { void schedules.refetch(); void logs.refetch(); } : undefined} />;
  }

  const scheduleRows = schedules.data?.results ?? [];
  const logRows = logs.data?.results ?? [];

  return (
    <div className="grid gap-5">
      <LockoutNotice machineId={machineId} />
      {feedEnabled ? <MaintenanceFeedControl makerspaceId={makerspaceId} /> : null}
      <MachineWorkOrders makerspaceId={makerspaceId} machineId={machineId} canCreate={canOperate && !retired} />
      <DowntimePanel machineId={machineId} canEdit={canEdit} />
      <MaintenanceSchedules
        metersEnabled={metersEnabled}
        makerspaceId={makerspaceId}
        machineId={machineId}
        schedules={scheduleRows}
        canEdit={canEdit}
        retired={retired}
        onComplete={setCompleting}
      />
      <Pages page={schedulePage} onChange={setSchedulePage} list={schedules} />
      {completing ? (
        <ScheduleCompletionForm
          key={completing.id}
          makerspaceId={makerspaceId}
          machineId={machineId}
          schedule={completing}
          onCancel={() => setCompleting(null)}
          onCompleted={() => setCompleting(null)}
        />
      ) : null}
      {canOperate && !retired ? (
        <MaintenanceLogForm makerspaceId={makerspaceId} machineId={machineId} />
      ) : null}
      <section className="grid gap-3" aria-labelledby="maintenance-history-title">
        <h3 id="maintenance-history-title" className="title-section">
          {t`Maintenance history`}</h3>
        {!logRows.length ? (
          <EmptyState
            message={t`No maintenance logged. Record the first completed maintenance.`}
          />
        ) : null}
        {logRows.map((log) => (
          <details key={log.id} className="grid gap-3">
            <summary className="flex min-h-11 cursor-pointer list-none flex-col justify-center text-sm marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
              <ListRow title={log.summary} meta={log.cost != null ? t`Cost ${ph({ cost: formatMoney(log.cost, log.cost_currency ?? "") })}` : undefined} right={<RelativeTime date={log.performed_at} exact />} />
            </summary>
            <div className="mt-3 border-t border-line pt-3 text-sm text-muted">
              {log.parts_note ? (
                <p className="whitespace-pre-wrap break-words">{log.parts_note}</p>
              ) : <p>{t`No parts notes.`}</p>}
              <MaintenanceDocuments
                machineId={machineId}
                logId={log.id}
                documents={log.documents}
                canDelete={canEdit}
                retired={retired}
              />
            </div>
          </details>
        ))}
        <Pages page={logPage} onChange={setLogPage} list={logs} />
      </section>
    </div>
  );
}

function Pages({ page, onChange, list }: { page: number; onChange: (page: number) => void; list: { data?: { count: number }; isPlaceholderData: boolean } }) {
  const count = list.data?.count ?? 0;
  return <Pagination page={page} onChange={onChange} count={count} pageSize={MAINTENANCE_PAGE_SIZE}
    totalPages={Math.max(1, Math.ceil(count / MAINTENANCE_PAGE_SIZE))} disabled={list.isPlaceholderData} />;
}

function ScheduleCompletionForm({ makerspaceId, machineId, schedule, onCancel, onCompleted }: {
  makerspaceId: number;
  machineId: number;
  schedule: MaintenanceSchedule;
  onCancel: () => void;
  onCompleted: () => void;
}) {
  const [summary, setSummary] = useState(schedule.description);
  const [performedAt, setPerformedAt] = useState("");
  const [cost, setCost] = useState<CostValue>(EMPTY_COST);
  const currency = useSpaceCurrency(makerspaceId, Boolean(cost.cost)).currency;
  const [partsNote, setPartsNote] = useState("");
  useUnsavedWork([performedAt, partsNote].some(Boolean));
  const [setIdle, setSetIdle] = useState(false);
  const complete = useLogMaintenance(makerspaceId, machineId);

  return (
    <Modal open title={t`Complete scheduled maintenance`} onClose={onCancel} busy={complete.isPending}>
      <p className="mb-3 break-words text-sm text-muted">{schedule.description}</p>
      <form
        className="grid gap-2 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          complete.mutate({
            summary: summary.trim(),
            performed_at: performedAt ? instantOrText(performedAt) : undefined,
            ...costBody(cost, currency),
            parts_note: partsNote.trim(),
            set_idle: setIdle,
            schedule_id: schedule.id,
          }, { onSuccess: onCompleted });
        }}
      >
        <label className="eyebrow grid gap-1 sm:col-span-2">
          {t`Summary`}<input className="desk-input" value={summary}
            onChange={(event) => setSummary(event.target.value)} required />
        </label>
        <label className="eyebrow grid gap-1">
          {t`Performed at (optional)`}<DateBox className="desk-input w-full min-w-0" type="datetime-local" value={performedAt}
            onChange={(event) => setPerformedAt(event.target.value)} />
        </label>
        <MaintenanceCostInput currency={currency} value={cost} onChange={setCost} />
        <label className="eyebrow grid gap-1 sm:col-span-2">
          {t`Parts and notes (optional)`}<textarea className="desk-input min-h-20" value={partsNote}
            onChange={(event) => setPartsNote(event.target.value)} />
        </label>
        <label className="eyebrow flex min-h-11 items-center gap-2 sm:col-span-2">
          <input type="checkbox" checked={setIdle}
            onChange={(event) => setSetIdle(event.target.checked)} />
          {t`Set machine status to idle`}</label>
        <div className="flex flex-wrap gap-2 sm:col-span-2">
          <button className="desk-button-primary" type="submit"
            disabled={complete.isPending || !summary.trim()}>
            {complete.isPending ? <><BoxArt size={16} mono />{t`Completing...`}</> : t`Complete maintenance`}
          </button>
          <button className="desk-button-ghost" type="button" onClick={onCancel} disabled={complete.isPending}>
            {t`Cancel`}</button>
        </div>
      </form>
      {complete.error instanceof Error ? (
        <p className="mt-2 text-sm text-danger" role="alert">{complete.error.message}</p>
      ) : null}
    </Modal>
  );
}

function MaintenanceLogForm({ makerspaceId, machineId }: {
  makerspaceId: number;
  machineId: number;
}) {
  const [summary, setSummary] = useState("");
  const [performedAt, setPerformedAt] = useState("");
  const [cost, setCost] = useState<CostValue>(EMPTY_COST);
  const currency = useSpaceCurrency(makerspaceId, Boolean(cost.cost)).currency;
  const [partsNote, setPartsNote] = useState("");
  useUnsavedWork([summary, performedAt, partsNote, cost.cost].some(Boolean));
  const [setIdle, setSetIdle] = useState(false);
  const log = useLogMaintenance(makerspaceId, machineId);

  const reset = () => {
    setSummary("");
    setPerformedAt("");
    setCost(EMPTY_COST);
    setPartsNote("");
    setSetIdle(false);
  };

  return (
    <section aria-labelledby="log-maintenance-title">
      <h3 id="log-maintenance-title" className="title-section mb-3">
        {t`Log maintenance`}</h3>
      <form
        className="grid gap-2 rounded-lg border border-line bg-surface p-3 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          const input: LogInput = {
            summary: summary.trim(),
            performed_at: performedAt ? instantOrText(performedAt) : undefined,
            ...costBody(cost, currency),
            parts_note: partsNote.trim(),
            set_idle: setIdle,
          };
          log.mutate(input, { onSuccess: reset });
        }}
      >
        <label className="eyebrow grid gap-1 sm:col-span-2">
          {t`Summary`}<input className="desk-input" value={summary}
            onChange={(event) => setSummary(event.target.value)} required />
        </label>
        <label className="eyebrow grid gap-1">
          {t`Performed at (optional)`}<DateBox className="desk-input w-full min-w-0" type="datetime-local" value={performedAt}
            onChange={(event) => setPerformedAt(event.target.value)} />
        </label>
        <MaintenanceCostInput currency={currency} value={cost} onChange={setCost} />
        <label className="eyebrow grid gap-1 sm:col-span-2">
          {t`Parts and notes (optional)`}<textarea className="desk-input min-h-20" value={partsNote}
            onChange={(event) => setPartsNote(event.target.value)} />
        </label>
        <label className="eyebrow flex min-h-11 items-center gap-2 sm:col-span-2">
          <input type="checkbox" checked={setIdle}
            onChange={(event) => setSetIdle(event.target.checked)} />
          {t`Set machine status to idle`}</label>
        <button className="desk-button-primary justify-self-start" type="submit"
          disabled={log.isPending || !summary.trim()}>
          {log.isPending ? <><BoxArt size={16} mono />{t`Logging...`}</> : t`Log maintenance`}
        </button>
      </form>
      {log.error instanceof Error ? (
        <p className="mt-2 text-sm text-danger" role="alert">{log.error.message}</p>
      ) : null}
    </section>
  );
}
