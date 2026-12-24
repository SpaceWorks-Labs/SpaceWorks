import { t } from "@lingui/core/macro";
import type { QuizSettings } from "./types";
import { CommitNumberBox } from "../../components/ui/CommitNumber";

/** Form-level test settings (JOIN-B): pass mark, attempts and what a member sees after an attempt. */
export function QuizSettingsEditor({ value, onChange }: { value: QuizSettings; onChange: (value: QuizSettings) => void }) {
  return <fieldset className="grid gap-3 sm:grid-cols-3"><legend className="mb-1 text-sm font-semibold">{t`Test settings`}</legend>
    <label className="grid gap-1 text-sm">{t`Pass mark (percent)`}<CommitNumberBox live className="desk-input" min={0} max={100} value={value.pass_mark_percent}
      onCommit={passMark => onChange({ ...value, pass_mark_percent: passMark })} /></label>
    <label className="grid gap-1 text-sm">{t`Attempts allowed (empty for unlimited)`}<input className="desk-input" type="number" min={1} max={50} step={1} value={value.max_attempts ?? ""}
      onChange={e => onChange({ ...value, max_attempts: e.target.value === "" ? null : Math.max(1, Math.min(50, Math.trunc(Number(e.target.value) || 1))) })} /></label>
    <label className="grid gap-1 text-sm">{t`After an attempt, members see`}<select className="desk-input" value={value.show_results}
      onChange={e => onChange({ ...value, show_results: e.target.value as QuizSettings["show_results"] })}>
      <option value="none">{t`Only passed or failed`}</option><option value="score">{t`Their score`}</option><option value="full">{t`Score, right answers and feedback`}</option></select></label>
  </fieldset>;
}
