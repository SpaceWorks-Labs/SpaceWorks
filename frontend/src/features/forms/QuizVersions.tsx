import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState } from "../../components/ui";
import { formatDateTime, formatNumber } from "../../lib/format";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { quizKeys, quizStaffApi, type SchemaDiff } from "./quizApi";

function fieldLabel(field: string) {
  const labels: Record<string, string> = {
    label: t`Question label`,
    type: t`Question type`,
    required: t`Required`,
    help: t`Help text`,
    placeholder: t`Placeholder`,
    show_if: t`Conditions`,
    options: t`Choices`,
    bounds: t`Answer limits`,
    quiz: t`Grading rules`,
    scale: t`Scale`,
    grid: t`Grid`,
    pattern: t`Answer pattern`,
    pattern_message: t`Pattern error message`,
    visibility: t`Visibility`,
    profile_field_key: t`Saved details mapping`,
    sensitive: t`Sensitive answer`,
    disclosure: t`Answer disclosure`,
  };
  return Object.prototype.hasOwnProperty.call(labels, field) ? labels[field] : t`Other setting`;
}

function DiffView({ diff }: { diff: SchemaDiff }) {
  const none = !diff.added.length && !diff.removed.length && !diff.moved.length && !diff.changed.length && !diff.sections.length && !diff.settings.length;
  return <div className="grid gap-2 text-sm" aria-label={t`Changes from revision ${ph({ fromRevision: diff.from_revision })} to ${ph({ toRevision: diff.to_revision })}`} role="group">
    {none ? <p className="text-muted">{t`No differences.`}</p> : null}
    {diff.added.length ? <p>{t`Added`}: {diff.added.map(q => q.label).join(", ")}</p> : null}
    {diff.removed.length ? <p>{t`Removed`}: {diff.removed.map(q => q.label).join(", ")}</p> : null}
    {diff.moved.length ? <p>{t`Moved`}: {formatNumber(diff.moved.length)}</p> : null}
    {diff.changed.map(row => <p key={row.id}>{t`Changed`}: {row.label} ({[...new Set(Object.keys(row.fields).map(fieldLabel))].join(", ")})</p>)}
    {diff.sections.length ? <p>{t`Blocks changed`}: {formatNumber(diff.sections.length)}</p> : null}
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
    {list.isLoading ? <LogoLoader label={t`Loading version history…`} size={48} className="min-h-16 py-3" /> : null}
    {list.isSuccess && !rows.length ? <EmptyState message={t`No saved versions yet.`} /> : null}
    <ul className="grid gap-1 text-sm">{rows.map(row => <li key={row.revision} className="flex flex-wrap items-center gap-3">
      <span className="font-semibold">{t`Revision ${ph({ revision: row.revision })}`}{row.revision === current ? ` · ${t`current`}` : ""}</span>
      <span className="text-muted">{formatDateTime(row.created_at)}</span>
      {row.revision < current ? <button type="button" className="desk-button min-h-11" aria-label={t`Compare with current: revision ${ph({ revision: row.revision })}`} aria-pressed={older === row.revision} onClick={() => setPicked(row.revision)}>{t`Compare with current`}</button> : null}
    </li>)}</ul>
    {diff.isLoading ? <LogoLoader label={t`Loading version comparison…`} size={48} className="min-h-16 py-3" /> : null}
    {diff.data ? <DiffView diff={diff.data} /> : null}
  </section>;
}
