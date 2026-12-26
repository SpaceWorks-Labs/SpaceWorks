import { t } from "@lingui/core/macro";
import { type FormEvent } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "../platformSpaces/ActionDialog";
import { useSaveDrillSettings, type DrillSettings } from "./restoreDrillsApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";

/** Interval and archive-ready notice. */
export function DrillSettingsForm({ saved }: { saved: DrillSettings }) {
  const save = useSaveDrillSettings();
  const { value: days, loaded: loadedDays, set: setDays, saved: savedDays } = useServerDraft(String(saved.restore_drill_interval_days));
  const { value: notice, loaded: loadedNotice, set: setNotice, saved: savedNotice } = useServerDraft(saved.archive_ready_notice_enabled);
  const interval = parseIntegerDraft(days, 0, 365).value;
  const loadedInterval = parseIntegerDraft(loadedDays, 0).value;
  const daysValid = interval !== null;
  const dirty = interval !== loadedInterval || notice !== loadedNotice;
  useUnsavedWork(dirty);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (interval === null || !dirty || save.isPending) return;
    save.mutate(changedOnly({ restore_drill_interval_days: interval, archive_ready_notice_enabled: notice },
      { restore_drill_interval_days: loadedInterval ?? Number.NaN, archive_ready_notice_enabled: loadedNotice }),
      { onSuccess: () => { savedDays(days); savedNotice(notice); toast(t`Drill settings saved.`); } });
  };
  return <form className="grid gap-4" aria-label={t`Restore drill settings`} onSubmit={submit} noValidate>
    <Field label={t`Days between drills of each space`} hint={t`0 turns scheduled drills off. At most 365.`}
      error={daysValid ? undefined : t`Enter a whole number from 0 to 365.`}>
      <input className="desk-input sm:max-w-40" type="number" inputMode="numeric" min={0} max={365} step={1} value={shownBoxText(days)}
        onChange={event => setDays(boxText(event.target))} />
    </Field>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={notice} onChange={event => setNotice(event.target.checked)} />
      {t`Email the superadmins when a requested archive is ready`}</label>
    {save.error ? <p role="alert" className="text-sm text-danger">{actionErrorText(save.error)}</p> : null}
    <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!daysValid || !dirty || save.isPending}>
      {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save settings`}
    </button>
  </form>;
}
