import { t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../../components/ui/NumberTextInput";
import type { wireFieldErrors } from "../../fieldErrorWiring";
import { OptionalNumberInput } from "../../../../components/ui/NumberInput";
import type { ScheduleInput } from "./maintenanceApi";

const NO_ERRORS: ReturnType<typeof wireFieldErrors> = () => ({ control: {}, message: null });

/** `wire` places a 400 on these fields (UX-B); without it they show none. */
export function MaintenanceMeterFields({ value, change, wire = NO_ERRORS }: { value: ScheduleInput; change: (value: ScheduleInput) => void; wire?: ReturnType<typeof wireFieldErrors> }) {
  return <>
    <label className="grid gap-1 text-sm">{t`Trigger`}<select className="desk-input" value={value.trigger ?? "days"} onChange={event => change({ ...value, trigger: event.target.value as ScheduleInput["trigger"] })} {...wire("trigger").control}><option value="days">{t`Calendar`}</option><option value="usage">{t`Usage`}</option><option value="both">{t`Calendar or usage`}</option></select>{wire("trigger").message}</label>
    {value.trigger && value.trigger !== "days" ? <>
      <label className="grid gap-1 text-sm">{t`Usage hours`}<NumberTextInput decimals={2} className="desk-input" min={0.01} step="0.01" value={value.usage_hours ?? ""} onChange={text => change({ ...value, usage_hours: text || null })} {...wire("usage_hours").control} />{wire("usage_hours").message}</label>
      <label className="grid gap-1 text-sm">{t`Job count`}<OptionalNumberInput min={1} step={1} value={value.job_count ?? null} onChange={next => change({ ...value, job_count: next })} {...wire("job_count").control} />{wire("job_count").message}</label>
    </> : null}
  </>;
}
