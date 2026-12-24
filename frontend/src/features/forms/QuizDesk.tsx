import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, PagePager, StatusPill } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { formatDate } from "../../lib/format";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { guestErrorText } from "../guestPasses/api";
import { UnitLimitNote, useUnitLimited } from "../staff/units/unitLimit";
import { quizKeys, quizStaffApi, type QuizSummary } from "./quizApi";
import { QuizAttempts } from "./QuizAttempts";
import { QuizBuilder } from "./QuizBuilder";
import { QuizResultsView } from "./QuizResultsView";

type View = { mode: "list" } | { mode: "new" } | { mode: "edit" | "results" | "attempts"; id: number };

/** Members › Tests (JOIN-B): list, build, results, attempts and grading. The server gate is manage_members + `membership.quizzes`. */
export function QuizDesk({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [view, setView] = useState<View>({ mode: "list" });
  const [archived, setArchived] = useState(false);
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: quizKeys.list(makerspaceId, archived, page), queryFn: () => quizStaffApi.list(makerspaceId, archived, page) });
  const archive = useMutation({
    mutationFn: (row: QuizSummary) => quizStaffApi.archive(makerspaceId, row.id, row.archived_at === null),
    onSuccess: () => client.invalidateQueries({ queryKey: quizKeys.all(makerspaceId) }),
  });
  // Decision 2296: members of every unit take these tests, so only whole-space staff change them.
  const unitLimited = useUnitLimited(makerspaceId);
  const rows = list.data?.results ?? [];
  // P7-F7: leaving a test view puts focus back on the control that opened it (WCAG 2.4.3), not on <body>.
  const listRef = useRef<HTMLElement>(null);
  const origin = useRef<string | null>(null);
  const openView = (next: View, key: string) => { origin.current = key; setView(next); };
  useEffect(() => {
    if (view.mode !== "list" || origin.current === null) return;
    const scope = listRef.current;
    (scope?.querySelector<HTMLElement>(`[data-focus-key="${origin.current}"]`) ?? scope?.querySelector<HTMLElement>('[data-focus-key="new"]'))?.focus();
    origin.current = null;
  }, [view.mode]);
  // The last row of a page was archived away: step back instead of showing an empty page or its 404.
  const leaving = useStepBackPage(list, page, setPage);
  if (view.mode === "new") return <QuizBuilder makerspaceId={makerspaceId} quizId={null} onClose={() => setView({ mode: "list" })} />;
  if (view.mode === "edit") return <QuizBuilder makerspaceId={makerspaceId} quizId={view.id} readOnly={unitLimited} onClose={() => setView({ mode: "list" })} />;
  if (view.mode === "results" || view.mode === "attempts") return <div className="grid gap-3">
    <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => setView({ mode: "list" })}>{t`Back to tests`}</button>
    {view.mode === "results" ? <QuizResultsView makerspaceId={makerspaceId} quizId={view.id} /> : <QuizAttempts makerspaceId={makerspaceId} quizId={view.id} />}
  </div>;
  return <section ref={listRef} aria-label={t`Tests`} className="grid gap-3">
    <div className="flex flex-wrap items-center gap-3">
      {unitLimited ? <UnitLimitNote /> : <button type="button" className="desk-button-primary min-h-11" data-focus-key="new" onClick={() => openView({ mode: "new" }, "new")}>{t`New test`}</button>}
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={archived} onChange={e => { setArchived(e.target.checked); setPage(1); }} />{t`Show archived tests`}</label>
    </div>
    {list.isLoading ? <LogoLoader label={t`Loading tests…`} size={48} className="min-h-16 py-3" /> : null}
    {leaving ? null : <QueryErrors queries={[list]} />}
    {list.isSuccess && !rows.length ? <EmptyState message={archived ? t`No archived tests.` : t`No tests yet. Create one to check what members know.`} /> : null}
    <ul className="grid gap-3">{rows.map(row => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
      <div className="min-w-0 flex-1 basis-56"><p className="title-section break-words">{row.title}</p>
        <p className="text-sm text-muted">{t`Questions`}: {row.question_count} · {t`Attempts`}: {row.attempts} · {t`Revision ${ph({ revision: row.revision })}`} · {formatDate(row.updated_at)}</p></div>
      {row.archived_at ? <StatusPill tone="neutral" label={t`Archived`} /> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button min-h-11" aria-label={unitLimited ? t`View ${ph({ title: row.title })}` : t`Edit ${ph({ title: row.title })}`} data-focus-key={`edit-${row.id}`} onClick={() => openView({ mode: "edit", id: row.id }, `edit-${row.id}`)}>{unitLimited ? t`View` : t`Edit`}</button>
        <button type="button" className="desk-button min-h-11" aria-label={t`Results of ${ph({ title: row.title })}`} data-focus-key={`results-${row.id}`} onClick={() => openView({ mode: "results", id: row.id }, `results-${row.id}`)}>{t`Results`}</button>
        <button type="button" className="desk-button min-h-11" aria-label={t`Attempts at ${ph({ title: row.title })}`} data-focus-key={`attempts-${row.id}`} onClick={() => openView({ mode: "attempts", id: row.id }, `attempts-${row.id}`)}>{t`Attempts`}</button>
        {unitLimited ? null : <button type="button" className="desk-button min-h-11" disabled={archive.isPending} aria-label={row.archived_at ? t`Restore ${ph({ title: row.title })}` : t`Archive ${ph({ title: row.title })}`}
          onClick={() => archive.mutate(row)}>{row.archived_at ? t`Restore` : t`Archive`}</button>}
      </div>
    </li>)}</ul>
    {list.data ? <PagePager page={page} setPage={setPage} count={list.data.count} next={list.data.next} disabled={list.isFetching} /> : null}
    {archive.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(archive.error)}</p> : null}
  </section>;
}
