import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { ActionControl, EmptyState, ErrorBlock, Field, Pagination, StatusPill } from '../../../components/ui';
import { usePeoplesChoiceBallots } from './peoplesChoiceApi';
import type { Scope } from './types';
import { isRetryable } from '../../../lib/api/errors';
import { useStepBackPage } from "../../../lib/useStepBackPage";

/** Who voted, to spot throwaway or duplicate accounts. Never which project each person chose. */
export function PeoplesChoiceBallots({ scope }: { scope: Scope }) {
  const [page, setPage] = useState(1);
  const { list, voidBallot } = usePeoplesChoiceBallots(scope, page);
  useStepBackPage(list, page, setPage);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  return <section className="grid gap-3" aria-label={t`People's choice ballots`}>
    <h4 className="font-semibold">{t`Ballots`}</h4>
    <p className="text-sm text-muted">{t`A voided ballot stops counting, and that person cannot vote again. Ballots are final once you publish.`}</p>
    <ErrorBlock error={list.error || voidBallot.error} onRetry={isRetryable(list.error) ? () => void list.refetch() : undefined} />
    {list.data && !list.data.count ? <EmptyState title={t`No ballots yet`} description={t`Ballots appear here as members vote.`} /> : null}
    <ul className="grid gap-2">{list.data?.results.map(row => <li key={row.handle} className="grid gap-2 rounded-xl border border-line bg-panel p-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">{row.voter_name}</p>
        <div className="flex flex-wrap gap-2">{row.attended ? <StatusPill label={t`Checked in`} tone="success" /> : null}
          {row.changed ? <StatusPill label={t`Changed their vote`} /> : null}{row.voided ? <StatusPill label={t`Voided`} tone="danger" /> : null}</div></div>
      {row.voided && row.void_reason ? <p className="text-sm text-muted">{t`Reason: ${ph({ voidReason: row.void_reason })}`}</p> : null}
      {row.allowed_actions.includes('void') ? <div className="flex flex-wrap items-end gap-2">
        <Field label={t`Reason for voiding`}><input className="desk-input min-h-11" maxLength={300} value={reasons[row.handle] ?? ''}
          onChange={e => setReasons(value => ({ ...value, [row.handle]: e.target.value }))} /></Field>
        <ActionControl action={{ label: t`Void ballot`, tone: 'danger', disabled: voidBallot.isPending || !(reasons[row.handle] ?? '').trim(),
          onClick: () => voidBallot.mutate({ handle: row.handle, version: row.version, reason: (reasons[row.handle] ?? '').trim() }),
          confirm: { title: t`Void this ballot?`, message: t`The vote of ${ph({ voterName: row.voter_name })} stops counting and they cannot vote again. This cannot be undone.` } }} /></div> : null}
    </li>)}</ul>
    {list.data ? <Pagination page={page} totalPages={Math.max(1, Math.ceil(list.data.count / 24))} pageSize={24} count={list.data.count} onChange={setPage} /> : null}
  </section>;
}
