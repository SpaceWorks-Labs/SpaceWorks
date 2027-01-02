import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { formatNumber, formatPercent } from "../../lib/format";
import { quizKeys, quizStaffApi, type QuestionSummary } from "./quizApi";

function optionLabel(question: QuestionSummary, id: string) {
  if (question.type === "yes_no") {
    if (id === "yes") return t`Yes`;
    if (id === "no") return t`No`;
  }
  const labels = question.option_labels;
  return labels && Object.prototype.hasOwnProperty.call(labels, id) ? labels[id] : t`Unknown option`;
}

/** Results of a test at its current revision: pass counts and a summary for every scored question. */
export function QuizResultsView({ makerspaceId, quizId }: { makerspaceId: number; quizId: number }) {
  const results = useQuery({ queryKey: quizKeys.results(makerspaceId, quizId), queryFn: () => quizStaffApi.results(makerspaceId, quizId) });
  const data = results.data;
  return <section aria-label={t`Test results`} className="grid gap-4">
    {results.isLoading ? <LogoLoader label={t`Loading results…`} size={48} className="min-h-16 py-3" /> : null}
    <QueryErrors queries={[results]} />
    {data && !data.attempts ? <EmptyState message={t`No attempts at this revision yet.`} /> : null}
    {data?.attempts ? <>
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
        {([[t`Attempts`, data.attempts], [t`Passed`, data.passed], [t`Failed`, data.failed], [t`Awaiting grading`, data.pending_review],
          [t`Average score`, data.average_percent === null ? "–" : formatPercent(data.average_percent / 100, { maximumFractionDigits: 2 })]] as const).map(([label, value]) =>
          <div key={label} className="rounded-xl border border-line bg-panel p-3"><dt className="text-muted">{label}</dt><dd className="title-section">{typeof value === "number" ? formatNumber(value) : value}</dd></div>)}
      </dl>
      <ul className="grid gap-3">{data.questions.filter(q => q.max_points > 0 || q.answered > 0).map(q => <li key={q.id} className="rounded-2xl border border-line bg-panel p-4">
        <p className="title-section break-words">{q.label}</p>
        <p className="text-sm text-muted">{t`Answered`}: {formatNumber(q.answered)} · {t`Right`}: {formatNumber(q.correct)} · {t`Wrong`}: {formatNumber(q.incorrect)} · {t`Awaiting grading`}: {formatNumber(q.pending)}</p>
        {Object.keys(q.choices).length ? <p className="text-sm">{Object.entries(q.choices).map(([id, count]) => {
          const label = optionLabel(q, id);
          return t`${label}: ${ph({ count: formatNumber(count) })}`;
        }).join(" · ")}</p> : null}
      </li>)}</ul>
    </> : null}
  </section>;
}
