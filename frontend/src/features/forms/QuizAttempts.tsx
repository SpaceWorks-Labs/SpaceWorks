import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, ErrorBlock, Field, PagePager, SearchField, StatusPill } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { formatDateTime, formatNumber } from "../../lib/format";
import { guestErrorText } from "../guestPasses/api";
import { QuestionInput } from "./QuestionInput";
import { quizKeys, quizStaffApi, type QuizStatus } from "./quizApi";
import { useStepBackPage } from "../../lib/useStepBackPage";

const tone = (status: QuizStatus) => status === "passed" ? "success" : status === "failed" ? "danger" : "warn";
const statusText = (status: QuizStatus) => status === "passed" ? t`Passed` : status === "failed" ? t`Failed` : t`Awaiting grading`;

/** One attempt with the member's answers; open answers can be graded here. */
function AttemptReview({ makerspaceId, attemptId, onDone }: { makerspaceId: number; attemptId: number; onDone: () => void }) {
  const client = useQueryClient();
  const detail = useQuery({ queryKey: quizKeys.attempt(makerspaceId, attemptId), queryFn: () => quizStaffApi.attempt(makerspaceId, attemptId) });
  const [scores, setScores] = useState<Record<string, string>>({});
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const data = detail.data;
  const pending = data?.result.pending_ids ?? [];
  const maxPoints = new Map(data?.schema.questions.map(q => [q.id, q.quiz?.points ?? 0]));
  const validScore = (id: string) => /^\d+$/.test(scores[id] ?? "") && Number(scores[id]) <= (maxPoints.get(id) ?? 0);
  const canGrade = pending.length > 0 && pending.every(validScore);
  const grade = useMutation({
    mutationFn: () => quizStaffApi.grade(makerspaceId, attemptId, Object.fromEntries(pending.map(id => [id, Number(scores[id])]))),
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({ queryKey: quizKeys.attempt(makerspaceId, attemptId) }), client.invalidateQueries({ queryKey: quizKeys.all(makerspaceId) })]);
      setScores({}); onDone();
    },
  });
  const answerOf = (id: string) => data?.answers.find(row => row.id === id)?.value;
  return <section aria-label={t`Attempt review`} className="grid gap-3 rounded-2xl border border-line p-4">
    <h3 ref={heading} tabIndex={-1} className="title-section">{t`Attempt review`}</h3>
    <QueryErrors queries={[detail]} />
    {detail.isLoading ? <LogoLoader label={t`Loading attempt…`} size={48} className="min-h-16 py-3" /> : null}
    {data ? <>
      <p className="title-section">{data.member_name} · {t`Attempt ${ph({ number: data.number })}`} · {data.result.points ?? 0}/{data.result.max_points ?? 0}</p>
      <ul className="grid gap-2">{data.schema.questions.filter(q => q.quiz?.points).map(q => {
        const verdict = data.result.questions?.find(row => row.id === q.id);
        const open = pending.includes(q.id);
        const answer = answerOf(q.id);
        const label = q.label;
        const max = maxPoints.get(q.id) ?? 0;
        const range = t`Enter a whole number from 0 to ${max}.`;
        return <li key={q.id} className="grid gap-1 text-sm">
          <p className="font-semibold">{q.label} <span className="font-normal text-muted">({verdict?.points ?? 0}/{q.quiz?.points})</span></p>
          {answer != null && typeof answer === "object"
            ? <fieldset disabled><QuestionInput question={q} value={answer} onChange={() => {}} /></fieldset>
            : <p className="whitespace-pre-wrap break-words text-ink">
              {answer == null ? t`No answer submitted.` : typeof answer === "boolean" ? (answer ? t`Yes` : t`No`)
                : typeof answer === "number" ? formatNumber(answer) : String(answer)}
            </p>}
          {open ? <Field className="max-w-xs" label={t`Points awarded for ${label}`} hint={range}
            error={scores[q.id] && !validScore(q.id) ? range : undefined}>
            <input className="desk-input" type="number" min={0} max={max} step={1}
              value={scores[q.id] ?? ""} onChange={e => setScores({ ...scores, [q.id]: e.target.value })} />
          </Field> : null}
        </li>;
      })}</ul>
      {pending.length ? <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={grade.isPending || !canGrade}
        onClick={() => grade.mutate()}>{t`Save grades`}</button> : null}
      {grade.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(grade.error)}</p> : null}
    </> : null}
    <button type="button" className="desk-button min-h-11 justify-self-start" onClick={onDone}>{t`Close attempt`}</button>
  </section>;
}

/** Attempts of a test, newest first, filterable to those awaiting staff grading. */
export function QuizAttempts({ makerspaceId, quizId }: { makerspaceId: number; quizId: number }) {
  const [status, setStatus] = useState("");
  const searchId = useId();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const filters = { status, search };
  const list = useQuery({
    queryKey: quizKeys.attempts(makerspaceId, quizId, filters, page),
    queryFn: () => quizStaffApi.attempts(makerspaceId, quizId, filters, page),
  });
  useStepBackPage(list, page, setPage);
  const exportCsv = useMutation({ mutationFn: () => quizStaffApi.exportAttempts(makerspaceId, quizId, filters) });
  const rows = list.data?.results ?? [];
  return <section aria-label={t`Attempts`} className="grid gap-3">
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm">{t`Show`}<select className="desk-input" value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}>
        <option value="">{t`All attempts`}</option><option value="pending_review">{t`Awaiting grading`}</option><option value="passed">{t`Passed`}</option><option value="failed">{t`Failed`}</option></select></label>
      <div className="grid gap-1 text-sm">
        <label htmlFor={searchId}>{t`Search attempts by member name or email`}</label>
        <SearchField id={searchId} maxLength={200} value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} />
      </div>
      <button type="button" className="desk-button min-h-11" disabled={exportCsv.isPending || !list.data?.count}
        onClick={() => exportCsv.mutate()}>{exportCsv.isPending ? t`Preparing CSV…` : t`Download attempts CSV`}</button>
    </div>
    <ErrorBlock error={exportCsv.error} onRetry={() => exportCsv.mutate()} />
    {list.isLoading ? <LogoLoader label={t`Loading attempts…`} size={48} className="min-h-16 py-3" /> : null}
    <QueryErrors queries={[list]} />
    {list.isSuccess && !rows.length ? <EmptyState message={t`No matching attempts.`} /> : null}
    <ul className="grid gap-2">{rows.map(row => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-panel p-3">
      <div className="min-w-0 flex-1 basis-56"><p className="title-section break-words">{row.member_name}</p>
        <p className="text-sm text-muted">{t`Attempt ${ph({ number: row.number })}`} · {t`Revision ${ph({ quizRevision: row.quiz_revision })}`} · {formatDateTime(row.submitted_at)}</p></div>
      <StatusPill tone={tone(row.status)} label={statusText(row.status)} />
      <button type="button" className="desk-button min-h-11" aria-label={t`Review attempt ${ph({ number: row.number })} by ${ph({ memberName: row.member_name })}`} onClick={() => setOpen(row.id)}>
        {row.status === "pending_review" ? t`Grade` : t`Review`}</button>
    </li>)}</ul>
    {list.data ? <PagePager page={page} setPage={setPage} count={list.data.count} next={list.data.next} disabled={list.isFetching} /> : null}
    {open !== null ? <AttemptReview key={open} makerspaceId={makerspaceId} attemptId={open} onDone={() => setOpen(null)} /> : null}
  </section>;
}
