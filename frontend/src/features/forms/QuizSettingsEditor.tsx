import { t } from "@lingui/core/macro";
import { useId } from "react";
import type { QuizSettings } from "./types";
import { CommitNumberBox } from "../../components/ui/CommitNumber";
import { OptionalNumberInput } from "../../components/ui/NumberInput";

/** True while the attempts box holds text that is not a whole number; the test builder will not save it. */
export const attemptsUnreadable = (attempts: number | null) => attempts !== null && !Number.isInteger(attempts);

/** Form-level test settings (JOIN-B): pass mark, attempts and what a member sees after an attempt. */
export function QuizSettingsEditor({ value, onChange }: { value: QuizSettings; onChange: (value: QuizSettings) => void }) {
  // line-web-04b-r5: empty is unlimited (the label says so); unreadable text (NaN) or a part number is named at the box and
  // never saved, instead of becoming unlimited or 1. A typed whole number is kept within 1 to 50.
  const attemptsId = useId();
  const attemptsBad = attemptsUnreadable(value.max_attempts);
  const attempts = (typed: number | null) => typed !== null && Number.isInteger(typed) ? Math.max(1, Math.min(50, typed)) : typed;
  return <fieldset className="grid gap-3 sm:grid-cols-3"><legend className="mb-1 text-sm font-semibold">{t`Test settings`}</legend>
    <label className="grid gap-1 text-sm">{t`Pass mark (percent)`}<CommitNumberBox live className="desk-input" min={0} max={100} value={value.pass_mark_percent}
      onCommit={passMark => onChange({ ...value, pass_mark_percent: passMark })} /></label>
    <label className="grid gap-1 text-sm"><span id={`${attemptsId}-label`}>{t`Attempts allowed (empty for unlimited)`}</span><OptionalNumberInput className="desk-input" min={1} max={50} step={1} value={value.max_attempts}
      aria-labelledby={`${attemptsId}-label`} aria-describedby={attemptsBad ? attemptsId : undefined} onChange={typed => onChange({ ...value, max_attempts: attempts(typed) })} />
      {attemptsBad ? <span id={attemptsId} className="text-xs text-danger">{t`Enter a whole number.`}</span> : null}</label>
    <label className="grid gap-1 text-sm">{t`After an attempt, members see`}<select className="desk-input" value={value.show_results}
      onChange={e => onChange({ ...value, show_results: e.target.value as QuizSettings["show_results"] })}>
      <option value="none">{t`Only passed or failed`}</option><option value="score">{t`Their score`}</option><option value="full">{t`Score, right answers and feedback`}</option></select></label>
  </fieldset>;
}
