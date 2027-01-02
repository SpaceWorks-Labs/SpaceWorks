import { t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { QuestionInput } from "./QuestionInput";
import type { Question, QuestionQuiz } from "./types";
import { CommitNumberBox } from "../../components/ui/CommitNumber";
import { OptionalNumberInput } from "../../components/ui/NumberInput";

/** Types a test offers and can score. The rest (money, files, itineraries, personal details, signatures) never carry points. */
export const QUIZ_TYPES = ["short_text", "long_text", "number", "date", "single_choice", "multi_choice", "yes_no", "linear_scale", "rating",
  "grid_single", "grid_multi", "dropdown", "time"] as const;
const OPEN_ONLY = ["long_text"];

/**
 * Test mode for one question (JOIN-B): points, the answer key, who grades it and the feedback. The key is entered with the
 * same input a member sees, so it can never be a shape the question cannot answer. Open answers have no key; staff grade them.
 */
export function QuizQuestionEditor({ question: q, onChange }: { question: Question; onChange: (q: Question) => void }) {
  const keyLabel = useId();
  const rule: QuestionQuiz = q.quiz ?? { points: 0 };
  const set = (patch: Partial<QuestionQuiz>) => {
    const next = { ...rule, ...patch };
    for (const key of Object.keys(next) as (keyof QuestionQuiz)[]) if (next[key] === undefined) delete next[key];
    onChange({ ...q, quiz: next });
  };
  const open = OPEN_ONLY.includes(q.type) || rule.manual === true;
  const shortKey = Array.isArray(rule.correct) ? (rule.correct as string[]).join("\n") : "";
  const [draft, setDraft] = useState<string>();
  const toleranceId = useId();
  const toleranceBad = typeof rule.tolerance === "number" && Number.isNaN(rule.tolerance);
  return <fieldset className="grid gap-3 rounded-xl border border-line p-3"><legend className="text-sm font-semibold">{t`Test scoring`}</legend>
    <label className="grid max-w-xs gap-1 text-sm">{t`Points`}<CommitNumberBox live className="desk-input" min={0} max={1000} value={rule.points}
      onCommit={points => set({ points })} /></label>
    {rule.points > 0 && !OPEN_ONLY.includes(q.type) ? <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={open}
      onChange={e => set(e.target.checked ? { manual: true, correct: undefined, tolerance: undefined } : { manual: undefined })} />{t`Staff grade this answer by hand`}</label> : null}
    {rule.points > 0 && open ? <p className="text-sm text-muted">{t`There is no answer key. The attempt waits for staff to award points.`}</p> : null}
    {rule.points > 0 && !open ? <div className="grid gap-2" role="group" aria-labelledby={keyLabel}><p id={keyLabel} className="text-sm font-semibold">{t`Correct answer`}</p>
      {q.type === "short_text"
        ? <label className="grid gap-1 text-sm">{t`Accepted answers, one per line (capitals do not matter)`}<textarea className="desk-input min-h-20" required maxLength={2000}
          value={draft ?? shortKey} onChange={e => setDraft(e.target.value)}
          onBlur={e => {
            set({ correct: e.target.value.split("\n").map(line => line.trim()).filter(Boolean).slice(0, 20) });
            setDraft(undefined);
          }} /></label>
        : <QuestionInput question={{ ...q, id: `${q.id}-key`, required: false }} value={rule.correct} onChange={correct => set({ correct })} />}
      {/* line-web-04b-r5: empty is no tolerance; unreadable text is NaN, named here, and the test builder will not save it. */}
      {q.type === "number" ? <label className="grid max-w-xs gap-1 text-sm"><span id={`${toleranceId}-label`}>{t`Allowed difference (tolerance)`}</span><OptionalNumberInput className="desk-input" min={0} step="any"
        value={rule.tolerance ?? null} aria-labelledby={`${toleranceId}-label`} aria-describedby={toleranceBad ? toleranceId : undefined}
        onChange={tolerance => set({ tolerance: tolerance === null ? undefined : Number.isNaN(tolerance) ? tolerance : Math.max(0, tolerance) })} />
        {toleranceBad ? <span id={toleranceId} className="text-xs text-danger">{t`Enter a valid number.`}</span> : null}</label> : null}
    </div> : null}
    {rule.points > 0 ? <div className="grid gap-3 sm:grid-cols-2">{(["feedback_correct", "feedback_incorrect"] as const).map(key =>
      <label key={key} className="grid gap-1 text-sm">{key === "feedback_correct" ? t`Feedback when right` : t`Feedback when wrong`}
        <input className="desk-input" maxLength={500} value={rule[key] ?? ""} onChange={e => set({ [key]: e.target.value || undefined })} /></label>)}</div> : null}
  </fieldset>;
}
