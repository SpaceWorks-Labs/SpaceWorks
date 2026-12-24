import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { CollapsibleSection, EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill } from "../../../components/ui";
import { MobileReadinessPanel } from "./MobileReadinessPanel";
import { NativeAppForm } from "./NativeAppForm";
import { useNativeApps, type NativeApp } from "./nativeAppsApi";
import { PAGE_SIZE } from "./parityRequest";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const TONES = { pending: "neutral", approved: "success", revoked: "danger" } as const;
const environmentLabel = (value: string) => ({ production: t`production`, development: t`development` } as Record<string, string>)[value] ?? value;
const statusLabel = (value: string) => ({ pending: t`Pending`, approved: t`Approved`, revoked: t`Revoked` } as Record<string, string>)[value] ?? value;

/** "<platform> · <environment> · <scope> · changed <when> · approved by <who>"; the relative time stays an element. */
function AppMeta({ row }: { row: NativeApp }) {
  const when = <RelativeTime date={row.updated_at} inline exact />;
  const approver = row.approved_by;
  return <>{row.platform === "apple" ? t`Apple` : t`Android`} · {environmentLabel(row.environment)} · {row.makerspace ? t`space #${ph({ makerspace: row.makerspace })}` : t`whole deployment`}
    {" · "}<Trans>changed {when}</Trans>{approver ? <> · {t`approved by ${approver}`}</> : null}</>;
}

/** The Space Works mobile app identities this server accepts attested sign-ins from. Never deleted: revoke instead. */
export function MobileAppsSection() {
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const list = useNativeApps(page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  return <div className="grid gap-4">
    <p className="text-sm text-muted">{t`Only one approved app per platform and environment serves the whole deployment. Revoking an app ends every device sign-in it issued; the record stays for the audit trail.`}</p>
    <CollapsibleSection title={t`Register an app`} open={adding} onToggle={() => setAdding(!adding)}><NativeAppForm /></CollapsibleSection>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`mobile apps`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={t`No mobile app is registered yet.`} />
      : <div className="grid gap-3">{rows.map(row => <div key={row.id} className="grid gap-2">
        <ListRow title={row.app_id}
          meta={<AppMeta row={row} />}
          right={<div className="flex flex-wrap items-center gap-2">
            <StatusPill label={statusLabel(row.status)} tone={TONES[row.status]} />
            <button type="button" className="desk-button" aria-expanded={editing === row.id} aria-label={t`Edit ${ph({ appId: row.app_id })}`}
              onClick={() => setEditing(editing === row.id ? null : row.id)}>{t`Edit`}</button>
          </div>} />
        {editing === row.id ? <div className="rounded-xl border border-line bg-panel"><NativeAppForm row={row} onDone={() => setEditing(null)} /></div> : null}
      </div>)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    <MobileReadinessPanel />
  </div>;
}
