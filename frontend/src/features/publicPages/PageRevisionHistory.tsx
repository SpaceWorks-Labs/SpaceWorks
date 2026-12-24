import { formatLocale } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { usePageRevisions } from "./pageApi";
import type { PageOwner } from "./pageTypes";
import { Pagination } from "../../components/ui";
import { sectionLabels } from "./documentDefaults";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

export function PageRevisionHistory({ owner }: { owner: PageOwner }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const query = usePageRevisions(owner, open, page);
  useStepBackPage(query, page, setPage);
  return <section className="grid gap-3" aria-label={t`Revision history`}>
    <button type="button" className="desk-button justify-self-start" aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? t`Hide revision history` : t`Show revision history`}</button>
    {open ? <>
      {query.isLoading ? <LogoLoader label={t`Loading revision history…`} size={48} className="min-h-16 py-3" /> : null}
      {query.error ? <p role="alert">{isRetryable(query.error) ? t`Couldn't load history. ` : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`)}{isRetryable(query.error) ? <button type="button" className="desk-button" onClick={() => { void query.refetch(); }}>{t`Retry`}</button> : null}</p> : null}
      {!query.error && query.data ? <><ol className="grid gap-2">{query.data.results.map(row => <li key={row.id} className="rounded-xl border border-line p-3 text-sm"><time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString(formatLocale())}</time> · {row.created_by_display ?? t`Former editor`}<p>{row.summary.section_types.map(type => sectionLabels[type]).join(", ") || t`No sections`}</p></li>)}</ol>
        {!query.data.count ? <p className="text-sm text-muted">{t`No saved revisions yet.`}</p> : null}
        <Pagination page={page} pageSize={24} count={query.data.count} totalPages={Math.ceil(query.data.count / 24)} onChange={setPage} /></> : null}
    </> : null}
  </section>;
}
