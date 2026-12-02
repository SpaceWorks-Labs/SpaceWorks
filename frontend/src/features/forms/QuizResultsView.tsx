import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { quizKeys, quizStaffApi } from "./quizApi";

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
          [t`Average score`, data.average_percent === null ? "–" : `${data.average_percent}%`]] as const).map(([label, value]) =>
          <div key={label} className="rounded-xl border border-line bg-panel p-3"><dt className="text-muted">{label}</dt><dd className="title-section">{value}</dd></div>)}
      </dl>
      <ul className="grid gap-3">{data.questions.filter(q => q.max_points > 0 || q.answered > 0).map(q => <li key={q.id} className="rounded-2xl border border-line bg-panel p-4">
        <p className="title-section break-words">{q.label}</p>
        <p className="text-sm text-muted">{t`Answered`}: {q.answered} · {t`Right`}: {q.correct} · {t`Wrong`}: {q.incorrect} · {t`Awaiting grading`}: {q.pending}</p>
        {Object.keys(q.choices).length ? <p className="text-sm">{Object.entries(q.choices).map(([id, count]) => `${id}: ${count}`).join(" · ")}</p> : null}
      </li>)}</ul>
    </> : null}
  </section>;
}
