import { ph, plural, t } from "@lingui/core/macro";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { ConfirmDialog, ErrorText, PagePager, SearchField, StatusPill } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { isSurfaceOff } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { guestErrorText } from "../guestPasses/api";
import { memberFormInput } from "./conditions";
import { FormV2Fields } from "./FormV2Fields";
import { quizKeys, quizMemberApi, type MemberAttempt, type MemberQuiz, type QuizStatus } from "./quizApi";
import type { FieldErrors, FormState } from "./types";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { anyFilled, useUnsavedWork } from "../../lib/unsavedWork";

const EMPTY: FormState = { answers: {}, derivations: {}, save_choices: {}, saved_detail_versions: {} };
const tone = (status: QuizStatus) => status === "passed" ? "success" : status === "failed" ? "danger" : "warn";
const statusText = (status: QuizStatus) => status === "passed" ? t`Passed` : status === "failed" ? t`Not passed` : t`Waiting for staff to grade`;

/** What the member may know about an attempt: exactly the fields the test's "show results" setting lets the server send. */
export function AttemptSummary({ attempt }: { attempt: MemberAttempt }) {
  const { result } = attempt;
  return <li className="grid gap-1 rounded-xl border border-line p-3 text-sm">
    <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{t`Attempt ${ph({ attemptNumber: attempt.number })}`}</span>
      <StatusPill tone={tone(attempt.status)} label={statusText(attempt.status)} /><span className="text-muted">{formatDateTime(attempt.submitted_at)}</span></div>
    {result.points !== undefined ? <p>{t`Score`}: {result.points}/{result.max_points}{result.percent != null ? ` (${result.percent}%)` : ""}</p> : null}
    {result.questions?.map(row => <p key={row.id} className="text-muted">{row.label || t`Question`}: {row.points}/{row.max_points}{row.feedback ? ` · ${row.feedback}` : ""}</p>)}
  </li>;
}

/** The refused questions of a 400 `{ code, detail, fields: { <question id>: [...] } }`. */
function refusedAnswers(error: unknown): FieldErrors {
  if (!(error instanceof StructuredApiError) || error.status !== 400 || !error.body.fields || typeof error.body.fields !== "object") return {};
  return error.body.fields as FieldErrors; // already in the reader's language (screens-07 r2 F4)
}

function TestTaker({ makerspaceId, summary, onDone }: { makerspaceId: number; summary: MemberQuiz; onDone: () => void }) {
  const client = useQueryClient();
  const quizId = summary.id;
  const history = useQuery({ queryKey: quizKeys.memberAttempts(makerspaceId, quizId), queryFn: () => quizMemberApi.attempts(makerspaceId, quizId) });
  const archived = Boolean(summary.archived || history.data?.archived);
  const quiz = useQuery({ queryKey: quizKeys.memberOne(makerspaceId, quizId), queryFn: () => quizMemberApi.get(makerspaceId, quizId), enabled: !archived });
  const [state, setState] = useState<FormState>(EMPTY);
  const [confirming, setConfirming] = useState(false);
  useUnsavedWork(anyFilled(state.answers));
  const operation = useRef<{ body: string; key: string } | null>(null);
  const submit = useMutation({
    mutationFn: () => {
      const answers = memberFormInput(quiz.data!.schema!, state).answers;
      const revision = quiz.data!.revision;
      const body = JSON.stringify([quizId, revision, answers]);
      if (operation.current?.body !== body) operation.current = { body, key: crypto.randomUUID() };
      return quizMemberApi.submit(makerspaceId, quizId, answers, revision, operation.current.key);
    },
    onSuccess: async () => { operation.current = null; setState(EMPTY); await client.invalidateQueries({ queryKey: quizKeys.member(makerspaceId) }); },
    // The test was edited while it was open (409 `quiz_changed`, decision 1133): load the new questions and start the
    // answers again. No attempt was used, and the person is told so.
    onError: async (error) => {
      if (error instanceof StructuredApiError && error.code === "quiz_changed") {
        setState(EMPTY);
        await client.invalidateQueries({ queryKey: quizKeys.memberOne(makerspaceId, quizId) });
      } else if (error instanceof StructuredApiError && error.code === "awaiting_review") {
        await client.invalidateQueries({ queryKey: quizKeys.memberAttempts(makerspaceId, quizId) });
      } else if (error instanceof StructuredApiError && error.status === 404) {
        await client.invalidateQueries({ queryKey: quizKeys.member(makerspaceId) });
      }
    },
  });
  const changed = submit.error instanceof StructuredApiError && submit.error.code === "quiz_changed";
  const reviewConflict = submit.error instanceof StructuredApiError && submit.error.code === "awaiting_review";
  // screens-07 F11: the server names the questions it refused; mark them and go to the first one.
  const refused = refusedAnswers(submit.error);
  const marked = quiz.data?.schema?.questions.some(question => refused[question.id]) ?? false;
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (submit.error) form.current?.querySelector('[role="alert"][id^="question-"]')?.closest("fieldset")
      ?.querySelector<HTMLElement>("input, select, textarea, button")?.focus();
  }, [submit.error]);
  const left = history.data?.attempts_left;
  const passed = history.data?.results.some(row => row.status === "passed");
  const awaitingReview = history.data?.results.some(row => row.status === "pending_review") ?? false;
  const locked = !awaitingReview && (left === 0 || passed);
  const maxAttempts = quiz.data?.schema?.quiz?.max_attempts;
  const submitDisabled = archived || !history.isSuccess || awaitingReview || locked || submit.isPending;
  const commit = () => { if (!submitDisabled) submit.mutate(); };
  const display = archived ? summary : quiz.data;
  return <section aria-label={display?.title ?? t`Test`} className="grid gap-3">
    {(!archived && quiz.isLoading) || history.isLoading ? <LogoLoader label={t`Loading test…`} size={48} className="min-h-16 py-3" /> : null}
    <QueryErrors queries={archived ? [history] : [quiz, history]} />
    {display ? <><h3 className="title-section">{display.title}</h3>{display.description ? <p className="text-sm text-muted">{display.description}</p> : null}</> : null}
    {archived ? <p className="text-sm text-muted">{t`This test is archived. You can still view your attempts.`}</p>
      : left != null ? <p className="text-sm text-muted">{t`Attempts left`}: {left}</p> : null}
    {awaitingReview ? <p className="text-sm">{t`Your last attempt is waiting for staff to grade it.`}</p> : null}
    {archived ? null : locked ? <p className="text-sm">{passed ? t`You have passed this test.` : t`You have used every attempt.`}</p>
      : quiz.data?.schema ? <form ref={form} className="grid gap-4" onSubmit={e => {
        e.preventDefault();
        if (submitDisabled) return;
        if (maxAttempts != null) setConfirming(true);
        else commit();
      }}>
        <FormV2Fields schema={quiz.data.schema} value={state} onChange={setState} errors={refused} allowSavedDetails={false} showDisclosure={false} />
        <button className="desk-button-primary min-h-11 justify-self-start" type="submit" disabled={submitDisabled}>{t`Submit answers`}</button>
      </form> : null}
    {!archived && confirming && maxAttempts != null ? <ConfirmDialog open title={t`Submit this attempt?`}
      message={plural(maxAttempts, { one: "This uses your only attempt.", other: "This uses 1 of your # attempts." })}
      confirmLabel={t`Submit answers`} onCancel={() => setConfirming(false)}
      onConfirm={() => { setConfirming(false); commit(); }} /> : null}
    {changed ? <p role="alert" className="text-sm text-danger">{t`This test was edited while you were answering. The new questions are loaded. Your answers were cleared and no attempt was used, so answer again.`}</p>
      : submit.error && !(awaitingReview && reviewConflict) && !(archived && submit.error instanceof StructuredApiError && submit.error.status === 404)
        ? <p role="alert" className="text-sm text-danger">{marked ? t`Some answers need another look. They are marked above.` : guestErrorText(submit.error)}</p> : null}
    {submit.data && !history.data?.results.some(row => row.id === submit.data?.id) ? <ul aria-label={t`Your result`} className="grid gap-2"><AttemptSummary attempt={submit.data} /></ul> : null}
    {history.data?.results.length ? <><h4 className="text-sm font-semibold">{t`Your attempts`}</h4>
      <ul className="grid gap-2">{history.data.results.map(row => <AttemptSummary key={row.id} attempt={row} />)}</ul></> : null}
    <button type="button" className="desk-button min-h-11 justify-self-start" onClick={onDone}>{t`Back to tests`}</button>
  </section>;
}

/** The test a machine sent the member to: `?test=<id>#tests` (persona-fx-workshop F2). Its title comes with the test itself. */
function linkedTest(): MemberQuiz | null {
  const id = Number(new URLSearchParams(window.location.search).get("test"));
  return Number.isInteger(id) && id > 0 && window.location.hash === "#tests" ? { id, title: "", description: "" } as MemberQuiz : null;
}

/** Member Home › Tests (JOIN-B). Renders nothing while the switch is off (the server answers 404) or when there is no test. */
export function MemberQuizzes({ makerspaceId }: { makerspaceId: number }) {
  const [open, setOpen] = useState<MemberQuiz | null>(linkedTest);
  const searchId = useId();
  const [search, setSearch] = useState("");
  const [searched, setSearched] = useState(false);
  const [page, setPage] = useState(1);
  const query = search.trim();
  const list = useQuery({ queryKey: quizKeys.member(makerspaceId, query, page), queryFn: () => quizMemberApi.list(makerspaceId, query, page),
    retry: false, placeholderData: keepPreviousData });
  useStepBackPage(list, page, setPage);
  // P7-F7: "Back to tests" puts focus back on the row's own Open button instead of <body>.
  const listRef = useRef<HTMLElement>(null);
  const origin = useRef<number | null>(null);
  useEffect(() => {
    if (open !== null || origin.current === null) return;
    listRef.current?.querySelector<HTMLElement>(`[data-focus-key="open-${origin.current}"]`)?.focus();
    origin.current = null;
  }, [open]);
  // A link to `#tests` arrives before the list has loaded, so the page's own hash scroll finds nothing.
  const shown = Boolean(list.data);
  useEffect(() => {
    if (!shown || window.location.hash !== "#tests") return;
    listRef.current?.scrollIntoView?.({ block: "start" });
    listRef.current?.focus({ preventScroll: true });
  }, [shown]);
  if (list.error && isSurfaceOff(list.error)) return null;
  const rows = list.data?.results ?? [];
  const paged = page > 1 || Boolean(list.data?.next);
  if (list.isSuccess && !rows.length && !open && !searched) return null;
  if (!list.data && !list.error && !searched) return null;
  return <section ref={listRef} id="tests" tabIndex={-1} aria-label={t`Tests`} className="scroll-mt-24 grid gap-3 rounded-2xl border border-line bg-panel p-4">
    <h2 className="title-section">{t`Tests`}</h2>
    {list.error ? <ErrorText message={guestErrorText(list.error)} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} /> : null}
    {!open && (searched || paged) ? <div className="grid max-w-xs gap-1 text-sm">
      <label htmlFor={searchId}>{t`Find a test by title`}</label>
      <SearchField id={searchId} maxLength={200} value={search} onChange={event => { setSearched(true); setSearch(event.target.value); setPage(1); }} />
    </div> : null}
    {query && list.isSuccess && !rows.length ? <LiveStatus>{t`No matching tests.`}</LiveStatus> : null}
    {open !== null ? <TestTaker makerspaceId={makerspaceId} summary={rows.find(row => row.id === open.id) ?? open} onDone={() => setOpen(null)} />
      : <ul className="grid gap-2">{rows.map(row => <li key={row.id} className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-48"><p className="font-semibold break-words">{row.title}</p>{row.description ? <p className="text-sm text-muted">{row.description}</p> : null}</div>
        <button type="button" className="desk-button min-h-11" aria-label={row.archived ? t`View attempts for ${ph({ title: row.title })}` : t`Open ${ph({ title: row.title })}`} data-focus-key={`open-${row.id}`}
          onClick={() => { origin.current = row.id; setOpen(row); }}>
          {row.archived ? t`View attempts` : t`Open`}</button>
      </li>)}</ul>}
    {open === null && list.data ? <PagePager page={page} setPage={setPage} count={list.data.count} next={list.data.next} disabled={list.isFetching} /> : null}
  </section>;
}
