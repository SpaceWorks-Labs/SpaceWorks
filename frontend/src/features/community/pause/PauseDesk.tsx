import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, ErrorText, PagePager, StatusPill } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText } from "../../guestPasses/api";
import { pauseKeys, pauseStaffApi, type MembershipPause } from "./api";

/** Members › Pauses (decision 980): every pause in the space, who started it, when it resumes, and a resume action. */
export function PauseDesk({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: pauseKeys.staff(makerspaceId, page), queryFn: () => pauseStaffApi.list(makerspaceId, page) });
  const leaving = useStepBackPage(list, page, setPage);
  const resume = useMutation({
    mutationFn: (row: MembershipPause) => pauseStaffApi.resume(makerspaceId, row.membership),
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: pauseKeys.staff(makerspaceId).slice(0, 3) }),
      client.invalidateQueries({ queryKey: ["members", makerspaceId] }),
    ]),
  });
  const rows = list.isError ? [] : list.data?.results ?? [];
  return <section aria-label={t`Membership pauses`} className="grid gap-3">
    <p className="text-sm text-muted">{t`To pause a member, open their terms from the member list.`}</p>
    {list.isLoading ? <LogoLoader label={t`Loading pauses…`} size={48} className="min-h-16 py-3" /> : null}
    {leaving ? null : <QueryErrors queries={[list]} />}
    {list.isSuccess && !rows.length ? <EmptyState message={t`No pauses yet.`} /> : null}
    <ul className="grid gap-3">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
        <div className="min-w-0 flex-1 basis-56">
          <p className="title-section break-words">{row.member_name}</p>
          <p className="text-sm text-muted">{formatDate(row.starts_at)} → {formatDate(row.resumed_at ?? row.resume_at)}
            {row.requested_by_member ? ` · ${t`Asked for by the member`}` : ""}</p>
          {row.reason ? <p className="text-sm text-ink">{row.reason}</p> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill tone={row.status === "active" ? "warn" : "neutral"} label={row.status === "active" ? t`Paused` : t`Resumed`} />
          {row.status === "active" ? <button type="button" className="desk-button min-h-11" disabled={resume.isPending}
            aria-label={t`Resume now: ${ph({ memberName: row.member_name })}`} onClick={() => resume.mutate(row)}>{t`Resume now`}</button> : null}
        </div>
      </li>)}
    </ul>
    <PagePager page={page} setPage={setPage} count={list.data?.count} next={list.data?.next} disabled={list.isFetching} />
    {resume.error ? <ErrorText message={guestErrorText(resume.error)}
      onRetry={isRetryable(resume.error) && resume.variables ? () => resume.mutate(resume.variables!) : undefined} /> : null}
  </section>;
}
