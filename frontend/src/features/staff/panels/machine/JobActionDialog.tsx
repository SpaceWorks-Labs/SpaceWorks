import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import type { PrinterPool } from "../../../../generated/api";
import { ErrorText, Modal } from "../../../../components/ui";
import { isRetryable } from "../../../../lib/api/errors";
import { EntryFields } from "../../../machine-consumables/EntryFields";
import type { EntryValues } from "../../../machine-consumables/entries";
import { activeRows, claimedValues, consumableBlocker, consumableEntries, consumableLookup, CONSUMABLE_ACTIONS } from "./jobConsumableGate";
import { useJobConsumables } from "./jobConsumablesApi";
import type { Machine } from "../../machinesApi";
import { JobActionFields } from "./JobActionFields";
import { initialJobValues, jobActionBody, jobFormBlocker, type DialogAction, type JobFormValues } from "./jobActionBody";
import { actionErrorHelp } from "./jobLabels";
import { errorCode, useJobAction, type StaffJob } from "./machineJobsApi";
import { BoxArt } from "../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../components/ui/LiveStatus";

// Functions, not module constants: a module-level `t` keeps the locale it was imported in (UX-B P2).
const titles = (): Record<DialogAction, string> => ({
  accept: t`Accept job`, start: t`Start job`, quote: t`Send quote`, "request-changes": t`Ask for changes`, reject: t`Reject job`,
  complete: t`Complete job`, fail: t`Mark job failed`, collect: t`Hand over job`, urgent: t`Mark urgent`, assign: t`Assign to a machine`,
});
const confirmLabels = (): Partial<Record<DialogAction, string>> => ({ quote: t`Send quote`, "request-changes": t`Send to member`, reject: t`Reject job`,
  fail: t`Mark failed`, collect: t`Mark collected`, urgent: t`Pin as urgent`, assign: t`Save machine` });

type Props = {
  job: StaffJob; action: DialogAction; makerspaceId: number; typeId: number; machines: Machine[];
  pools: (machineId: string) => PrinterPool[]; unitLabel: string; hasPool: boolean; printer: boolean; onClose: () => void;
};

/** One modal for every board action. A priced type answering `quote_required` turns Accept into Send quote in place. */
export function JobActionDialog({ job, action: initialAction, makerspaceId, typeId, machines, pools, unitLabel, hasPool, printer, onClose }: Props) {
  const [action, setAction] = useState<DialogAction>(initialAction);
  const [values, setValues] = useState<JobFormValues>(() => initialJobValues(job));
  const [notice, setNotice] = useState("");
  const [typed, setEntries] = useState<EntryValues>({});
  const run = useJobAction(makerspaceId, typeId);
  const set = (patch: Partial<JobFormValues>) => setValues(current => ({ ...current,
    // A pool belongs to a machine: another machine drops it, or the hidden old pool would still be sent (F8).
    ...(patch.machine_id !== undefined && patch.machine_id !== current.machine_id ? { consumable_pool_id: "" } : {}), ...patch }));
  const code = errorCode(run.error);
  const help = actionErrorHelp();
  // Decision 341: the type's consumable profile. A refused or absent profile simply adds nothing to the form.
  const profile = useJobConsumables(makerspaceId, job.id, CONSUMABLE_ACTIONS.includes(action));
  const profileRows = activeRows(profile.data);
  const claimed = action === "complete" || action === "fail" ? claimedValues(profile.data) : {};
  const entries: EntryValues = { ...claimed, ...typed };
  const lookup = consumableLookup(action, profile);
  const waiting = lookup !== "loading" ? null : action === "quote" ? t`Loading what the job will use…` : t`Loading what was used…`;
  const blocker = waiting ?? jobFormBlocker(action, values) ?? (consumableBlocker(action, profile.data, entries) || null);
  const submit = () => run.mutate({ id: job.id, action, machineId: job.assigned_machine?.id, body: jobActionBody(action, values, { hasPool, printer, entries: consumableEntries(action, profile.data, entries) }) }, {
    onSuccess: onClose,
    onError: error => {
      if (action === "accept" && errorCode(error) === "quote_required") {
        setAction("quote");
        setNotice(help.quote_required);
        run.reset();
      }
    },
  });
  const poolMachine = action === "start" ? values.machine_id : String(job.preassigned_machine_id ?? job.assigned_machine?.id ?? machines[0]?.id ?? "");
  return <Modal open title={`${titles()[action]}: ${job.title}`} onClose={onClose} busy={run.isPending}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); if (!blocker && lookup === "known") submit(); }}>
      {notice ? <LiveStatus className="rounded-md border border-line bg-surface p-3 text-sm">{notice}</LiveStatus> : null}
      <JobActionFields action={action} values={values} set={set} machines={machines} pools={pools(poolMachine)}
        unitLabel={unitLabel} hasPool={hasPool} printer={printer} showOverride={action === "accept" && (code === "job_too_long" || values.override_length)} />
      {CONSUMABLE_ACTIONS.includes(action) && profileRows.length ? <section className="grid gap-2" aria-label={t`Consumables`}>
        <h3 className="title-section">{action === "quote" ? t`What the job will use` : t`What was used`}</h3>
        {Object.keys(claimed).length ? <p className="text-sm text-muted">{t({ id: "machines.consumables.claimPrefilled", message: "Filled in from the member’s report. Check each amount and correct it before saving." })}</p> : null}
        <EntryFields rows={action === "complete" ? profileRows.map(row => ({ ...row, required: row.required && !!profile.data?.missing_required.includes(row.key) })) : profileRows.map(row => ({ ...row, required: false }))} values={entries} onChange={setEntries} disabled={run.isPending} />
      </section> : null}
      {lookup === "failed" ? <ErrorText message={t`The materials for this job could not be loaded, so it cannot be sent yet. ${ph({ reason: profile.error?.message ?? "" })}`}
        onRetry={isRetryable(profile.error) ? () => { void profile.refetch(); } : undefined} /> : null}
      {run.error ? <p role="alert" className="text-sm text-danger">{(code && help[code]) ?? run.error.message}
        {code && help[code] && run.error.message !== help[code] ? <span className="mt-1 block text-muted">{run.error.message}</span> : null}</p> : null}
      <div className="sticky bottom-0 flex flex-wrap justify-end gap-2 border-t border-line bg-panel pt-3">
        {blocker ? <p className="mr-auto self-center text-sm text-muted">{blocker}</p> : null}
        <button type="button" className="desk-button-ghost" disabled={run.isPending} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className={action === "reject" || action === "fail" ? "desk-button-danger" : "desk-button-primary"}
          disabled={!!blocker || lookup !== "known" || run.isPending}>{run.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : confirmLabels()[action] ?? titles()[action]}</button>
      </div>
    </form>
  </Modal>;
}
