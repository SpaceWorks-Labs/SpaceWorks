import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, StatusPill } from "../../components/ui";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { formatDate, formatNumber } from "../../lib/format";
import { guestErrorText } from "../guestPasses/api";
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
  const list = useQuery({ queryKey: quizKeys.list(makerspaceId, archived), queryFn: () => quizStaffApi.list(makerspaceId, archived) });
  const archive = useMutation({
    mutationFn: (row: QuizSummary) => quizStaffApi.archive(makerspaceId, row.id, row.archived_at === null),
    onSuccess: () => client.invalidateQueries({ queryKey: quizKeys.all(makerspaceId) }),
  });
  if (view.mode === "new") return <QuizBuilder makerspaceId={makerspaceId} quizId={null} onClose={() => setView({ mode: "list" })} />;
  if (view.mode === "edit") return <QuizBuilder makerspaceId={makerspaceId} quizId={view.id} onClose={() => setView({ mode: "list" })} />;
  if (view.mode === "results" || view.mode === "attempts") return <div className="grid gap-3">
    <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => setView({ mode: "list" })}>{t`Back to tests`}</button>
    {view.mode === "results" ? <QuizResultsView makerspaceId={makerspaceId} quizId={view.id} /> : <QuizAttempts makerspaceId={makerspaceId} quizId={view.id} />}
  </div>;
  const rows = list.data?.results ?? [];
  return <section aria-label={t`Tests`} className="grid gap-3">
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="desk-button-primary min-h-11" onClick={() => setView({ mode: "new" })}>{t`New test`}</button>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={archived} onChange={e => setArchived(e.target.checked)} />{t`Show archived tests`}</label>
    </div>
    {list.isLoading ? <LogoLoader label={t`Loading tests…`} size={48} className="min-h-16 py-3" /> : null}
    <QueryErrors queries={[list]} />
    {list.isSuccess && !rows.length ? <EmptyState message={archived ? t`No archived tests.` : t`No tests yet. Create one to check what members know.`} /> : null}
    {list.data?.truncated ? <p className="text-sm text-muted">{t`Showing ${formatNumber(rows.length)} of ${formatNumber(list.data.count)} tests.`}</p> : null}
    <ul className="grid gap-3">{rows.map(row => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
      <div className="min-w-0 flex-1 basis-56"><p className="title-section break-words">{row.title}</p>
        <p className="text-sm text-muted">{t`Questions`}: {row.question_count} · {t`Attempts`}: {row.attempts} · {t`Revision ${row.revision}`} · {formatDate(row.updated_at)}</p></div>
      {row.archived_at ? <StatusPill tone="neutral" label={t`Archived`} /> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button min-h-11" aria-label={t`Edit ${row.title}`} onClick={() => setView({ mode: "edit", id: row.id })}>{t`Edit`}</button>
        <button type="button" className="desk-button min-h-11" aria-label={t`Results of ${row.title}`} onClick={() => setView({ mode: "results", id: row.id })}>{t`Results`}</button>
        <button type="button" className="desk-button min-h-11" aria-label={t`Attempts at ${row.title}`} onClick={() => setView({ mode: "attempts", id: row.id })}>{t`Attempts`}</button>
        <button type="button" className="desk-button min-h-11" disabled={archive.isPending} aria-label={row.archived_at ? t`Restore ${row.title}` : t`Archive ${row.title}`}
          onClick={() => archive.mutate(row)}>{row.archived_at ? t`Restore` : t`Archive`}</button>
      </div>
    </li>)}</ul>
    {archive.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(archive.error)}</p> : null}
  </section>;
}
