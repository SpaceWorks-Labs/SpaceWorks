import { JobActionFields } from "./JobActionFields";
import type { JobFormValues } from "./jobActionBody";
import type { ServiceDraft } from "./serviceDrafts";

type Values = ServiceDraft["actionValues"];

/** Decision 2138 (persona-fx-machines F6): the Service queue's Fail and Complete use the Queue board's own fields
 * (what went wrong, whose fault, pickup place), so a space fault re-queues the job and the member learns where to collect. */
export function ServiceOutcomeFields({ action, values, setValues, unitLabel, hasPool }: {
  action: "complete" | "fail"; values: Values; setValues: (values: Values) => void; unitLabel: string; hasPool: boolean;
}) {
  const job: JobFormValues = {
    machine_id: values.machine_id, consumable_pool_id: values.consumable_pool_id, estimated_minutes: values.estimated_minutes,
    quantity: values.actual_quantity, actual_minutes: values.actual_minutes, percent_complete: values.percent_complete,
    reason: values.reason, code: values.code ?? "", message: "", fault: values.fault ?? "", pickup_location: values.pickup_location ?? "",
    pickup_code: "", collector_name: "", note: "", override_length: false,
  };
  const set = (patch: Partial<JobFormValues>) => {
    const { quantity, ...rest } = patch;
    const known = Object.fromEntries(Object.entries(rest).filter(([key]) => key in job));
    setValues({ ...values, ...known, ...(quantity !== undefined ? { actual_quantity: quantity } : {}) });
  };
  return <JobActionFields action={action} values={job} set={set} machines={[]} pools={[]} unitLabel={unitLabel} hasPool={hasPool} showOverride={false} />;
}

/** The extra fields these two steps send, beside the console's own minutes and quantity. */
export function outcomeExtras(action: string, values: Values) {
  if (action === "complete") return values.pickup_location?.trim() ? { pickup_location: values.pickup_location.trim() } : {};
  if (action === "fail") return { ...(values.code ? { code: values.code } : {}), ...(values.fault ? { fault: values.fault } : {}) };
  return {};
}
