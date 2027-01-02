import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill } from "../../../components/ui";
import { DrillSettingsForm } from "./DrillSettingsForm";
import { PAGE_SIZE } from "./parityRequest";
import { useDrillOverview, useDrillReports, type DrillReport } from "./restoreDrillsApi";
import { RunDrillForm } from "./RunDrillForm";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/** The restore error codes a drill can record (backup SpaceRestoreError); unknown codes show raw. */
function drillErrorLabel(code: string): string {
  const labels: Record<string, string> = {
    archive_unreadable: t`archive unreadable`, archive_unavailable: t`archive unavailable`,
    archive_not_restorable: t`archive not restorable`, archive_digest_mismatch: t`archive does not match its digest`,
    archive_newer_than_code: t`archive newer than this server`, wrong_space: t`archive is for another space`,
    wrong_scope: t`archive has the wrong scope`, unsafe_input: t`unsafe archive contents`,
    integrity_check_failed: t`integrity check failed`, object_verification_failed: t`file verification failed`,
    dangling_references: t`dangling references`, encryption_failed: t`encryption failed`,
    server_identity_missing: t`server identity missing`, deployment_busy: t`server busy`, live_drift: t`live data changed`,
    drill_failed: t`drill could not complete`, drill_row_rejected: t`a row was rejected`, drill_row_count: t`row count mismatch`,
    drill_object_mismatch: t`file mismatch`, drill_not_isolated: t`drill database not isolated`,
    drill_keys_invalid: t`archive keys invalid`, drill_database_failed: t`drill database failed`,
  };
  return labels[code] ?? code;
}

/** The drill passed, but the backup it opened was made without files the storage had lost. */
const lackingLabel = (files: number) => plural(files, { one: "The backup lacks # file", other: "The backup lacks # files" });

function checksText(report: DrillReport) {
  const parts: string[] = [];
  const rows = report.checks.row_total;
  const files = report.checks.objects_verified;
  if (typeof rows === "number") parts.push(plural(rows, { one: "# row", other: "# rows" }));
  if (typeof files === "number") parts.push(plural(files, { one: "# file verified", other: "# files verified" }));
  if (report.outcome === "failed" && report.error_code) {
    const reason = drillErrorLabel(report.error_code);
    parts.push(t`error: ${reason}`);
  }
  return parts.length ? ` · ${parts.join(" · ")}` : "";
}

/** "started <when> · finished <when>" as one message, the relative times kept as elements. */
function DrillTimes({ report }: { report: DrillReport }) {
  const started = <RelativeTime date={report.started_at} inline exact />;
  if (!report.finished_at) return <Trans>started {started}</Trans>;
  const finished = <RelativeTime date={report.finished_at} inline exact />;
  return <Trans>started {started} · finished {finished}</Trans>;
}

function Reports() {
  const [page, setPage] = useState(1);
  const list = useDrillReports(page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  return <section className="grid gap-3" aria-labelledby="drill-reports-heading">
    <h3 id="drill-reports-heading" className="title-section">{t`Drill reports`}</h3>
    <p className="text-sm text-muted">
      {t`A passed drill proves that the backup opens, its rows fit and its files are intact. It does not check the database's own rules about when a row may be added, or links to accounts and other spaces.`}</p>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`drill reports`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={t`No drills have run yet.`} />
      : <div className="grid gap-3">{rows.map(report => <ListRow key={report.id}
        title={report.makerspace_name ?? t`Space #${ph({ makerspaceId: report.makerspace_id })} (deleted)`}
        meta={<><DrillTimes report={report} />{checksText(report)}{typeof report.checks.files_missing === "number" && report.checks.files_missing > 0
          ? <> <StatusPill tone="warn" label={lackingLabel(report.checks.files_missing)} /></> : null}</>}
        right={<StatusPill label={report.outcome === "passed" ? t`Passed` : t`Failed`} tone={report.outcome === "passed" ? "success" : "danger"} />} />)}
      </div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
  </section>;
}

/** Restore drills: schedule, run one now, read the reports. Key rotation and full recovery stay on the server. */
export function RestoreDrillsSection() {
  const overview = useDrillOverview();
  const data = overview.data;
  return <div className="grid gap-6">
    {overview.isLoading ? <LogoLoader size={48} className="min-h-32 py-3" />
      : overview.isError || !data ? <ErrorText resource={t`drill settings`} onRetry={isRetryable(overview.error) ? () => { void overview.refetch(); } : undefined} />
      : <>
        {data.configured ? null : <p role="note" className="rounded-control border border-line bg-surface px-3 py-2 text-sm text-ink">
          {t`Restore drills are not set up on this server yet, so none can run. Settings can still be saved.`}</p>}
        <section className="grid gap-3" aria-labelledby="drill-settings-heading">
          <h3 id="drill-settings-heading" className="title-section">{t`Schedule`}</h3>
          <DrillSettingsForm saved={data.settings} />
        </section>
        <section className="grid gap-3" aria-labelledby="drill-run-heading">
          <h3 id="drill-run-heading" className="title-section">{t`Run a drill now`}</h3>
          <RunDrillForm configured={data.configured} />
        </section>
      </>}
    <Reports />
    <section className="grid gap-2 rounded-xl border border-line bg-surface p-4" aria-labelledby="drill-server-heading">
      <h3 id="drill-server-heading" className="title-section">{t`Done on the server`}</h3>
      <p className="text-sm text-muted">
        {t`Platform key rotation (with the private key), whole-platform restore and recovery commands stay on the server by design.`}</p>
      {data?.key_rotation ? <p className="text-sm text-ink [overflow-wrap:anywhere]">{data.key_rotation}</p> : null}
    </section>
  </div>;
}
