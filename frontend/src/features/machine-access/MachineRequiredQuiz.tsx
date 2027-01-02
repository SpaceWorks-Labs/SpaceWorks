import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { ErrorBlock, PagePager, SearchField } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import type { Page } from "./api";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { UnitLimitNote } from "../staff/units/unitLimit";

type Quiz = { id: number; title: string };
type Setting = { required_quiz: Quiz | null; quizzes_enabled: boolean };

export function MachineRequiredQuiz({ machineId, unitLocked = false }: { machineId: number; unitLocked?: boolean }) {
  const searchId = useId();
  const [search, setSearch] = useState("");
  const [selection, setSelection] = useState("");
  const [page, setPage] = useState(1);
  const client = useQueryClient();
  const path = `/admin/machines/${machineId}/required-quiz`;
  const key = ["machine-required-quiz", machineId];
  const choices = useQuery({
    queryKey: [...key, search, page],
    queryFn: () => staffRequest<Page<Quiz> & Setting>(`${path}?${new URLSearchParams({ search, page: String(page) })}`),
  });
  useStepBackPage(choices, page, setPage);
  const save = useMutation({
    mutationFn: (quizId: number | null) => staffRequest<Setting>(path, {
      method: "PATCH", body: JSON.stringify({ quiz_id: quizId }),
    }),
    onSuccess: async setting => {
      setSelection("");
      client.setQueriesData<Page<Quiz> & Setting>({ queryKey: key }, data => data && { ...data, ...setting });
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const setting = choices.data;
  if (setting && !setting.quizzes_enabled && !setting.required_quiz) return null;
  return <section className="grid gap-3 rounded-xl border border-line bg-panel p-4" aria-label={t`Required test`}>
    <h3 className="title-section">{t`Required test`}</h3>
    <ErrorBlock error={choices.error} onRetry={() => { void choices.refetch(); }} />
    <ErrorBlock error={save.error} />
    {choices.isPending ? <LiveStatus>{t`Loading test requirement…`}</LiveStatus> : null}
    {setting ? <p className="text-sm text-muted">
      {setting.required_quiz ? t`Members must pass ${ph({ requiredQuizTitle: setting.required_quiz.title })} before using this machine.` : t`No test is required.`}
      {!setting.quizzes_enabled && setting.required_quiz ? <span className="block">{t`Tests are disabled. Access stays blocked until tests are enabled or the requirement is removed.`}</span> : null}
    </p> : null}
    {unitLocked ? <UnitLimitNote /> : <>{setting?.quizzes_enabled ? <div className="grid gap-3 sm:grid-cols-2">
      <div className="grid gap-1 text-sm">
        <label htmlFor={searchId}>{t`Find a test`}</label>
        <SearchField id={searchId} maxLength={200} value={search}
          onChange={event => { setSearch(event.target.value); setPage(1); setSelection(""); }} />
      </div>
      <label className="grid gap-1 text-sm">{t`Test to require`}
        <select className="desk-input" value={selection} onChange={event => setSelection(event.target.value)} disabled={choices.isFetching}>
          <option value="">{t`Choose a test`}</option>
          {choices.data?.results.map(quiz => <option key={quiz.id} value={quiz.id}>{quiz.title}</option>)}
        </select>
      </label>
    </div> : null}
    {setting?.quizzes_enabled && choices.data ? <PagePager page={page} setPage={value => { setPage(value); setSelection(""); }}
      count={choices.data.count} next={choices.data.next} disabled={choices.isFetching} /> : null}
    <div className="flex flex-wrap gap-2">
      {setting?.quizzes_enabled ? <button type="button" className="desk-button min-h-11"
        disabled={!selection || save.isPending || Number(selection) === setting.required_quiz?.id}
        onClick={() => save.mutate(Number(selection))}>{t`Require test`}</button> : null}
      {setting?.required_quiz ? <button type="button" className="desk-button min-h-11" disabled={save.isPending}
        onClick={() => save.mutate(null)}>{t`Remove test requirement`}</button> : null}
    </div></>}
  </section>;
}
