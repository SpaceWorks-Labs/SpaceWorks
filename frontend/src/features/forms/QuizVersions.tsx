import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { formatDateTime } from "../../lib/format";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { quizKeys, quizStaffApi, type SchemaDiff } from "./quizApi";

function DiffView({ diff }: { diff: SchemaDiff }) {
  const none = !diff.added.length && !diff.removed.length && !diff.moved.length && !diff.changed.length && !diff.sections.length && !diff.settings.length;
  return <div className="grid gap-2 text-sm" aria-label={t`Changes from revision ${diff.from_revision} to ${diff.to_revision}`} role="group">
    {none ? <p className="text-muted">{t`No differences.`}</p> : null}
    {diff.added.length ? <p>{t`Added`}: {diff.added.map(q => q.label).join(", ")}</p> : null}
    {diff.removed.length ? <p>{t`Removed`}: {diff.removed.map(q => q.label).join(", ")}</p> : null}
    {diff.moved.length ? <p>{t`Moved`}: {diff.moved.length}</p> : null}
    {diff.changed.map(row => <p key={row.id}>{t`Changed`}: {row.label} ({Object.keys(row.fields).join(", ")})</p>)}
    {diff.sections.length ? <p>{t`Blocks changed`}: {diff.sections.length}</p> : null}
    {diff.settings.length ? <p>{t`Test settings changed`}</p> : null}
  </div>;
}

/** Version history of a test with a revision-to-revision diff (staff only; members never see the key). */
export function QuizVersions({ makerspaceId, quizId }: { makerspaceId: number; quizId: number }) {
  const list = useQuery({ queryKey: quizKeys.versions(makerspaceId, quizId), queryFn: () => quizStaffApi.versions(makerspaceId, quizId) });
  const [picked, setPicked] = useState<number | null>(null);
  const rows = list.data?.results ?? [];
  const current = list.data?.current ?? 0;
  const older = picked ?? rows.find(row => row.revision < current)?.revision ?? null;
  const diff = useQuery({ queryKey: [...quizKeys.versions(makerspaceId, quizId), older, current], enabled: older !== null && older < current,
    queryFn: () => quizStaffApi.diff(makerspaceId, quizId, older as number, current) });
  return <section aria-label={t`Version history`} className="grid gap-3">
    <QueryErrors queries={[list, diff]} />
    <ul className="grid gap-1 text-sm">{rows.map(row => <li key={row.revision} className="flex flex-wrap items-center gap-3">
      <span className="font-semibold">{t`Revision ${row.revision}`}{row.revision === current ? ` · ${t`current`}` : ""}</span>
      <span className="text-muted">{formatDateTime(row.created_at)}</span>
      {row.revision < current ? <button type="button" className="desk-button min-h-11" aria-pressed={older === row.revision} onClick={() => setPicked(row.revision)}>{t`Compare with current`}</button> : null}
    </li>)}</ul>
    {diff.data ? <DiffView diff={diff.data} /> : null}
  </section>;
}
