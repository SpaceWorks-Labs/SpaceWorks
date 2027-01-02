import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { jobLabels } from "./keyCopy";
import type { KeyJob } from "./spaceKeysApi";

const TONES = { running: "warn", completed: "success", failed: "danger" } as const;
const LABELS = (): Record<KeyJob["status"], string> => ({ running: t`Running`, completed: t`Done`, failed: t`Failed` });

/** "40 records done, 2 skipped" plus the failure's diagnostic code (an exception name, shown as-is). */
function progress(job: KeyJob) {
  const done = job.rows_skipped
    ? t`${ph({ rowsDone: job.rows_done })} records done, ${ph({ rowsSkipped: job.rows_skipped })} skipped`
    : plural(ph({ rowsDone: job.rows_done }), { one: "# record done", other: "# records done" });
  return job.error_code ? t`${done} · error ${ph({ errorCode: job.error_code })}` : done;
}

/** Rotations, re-keys and re-indexes of this space, newest first; a running one shows its progress live. */
export function KeyJobsList({ jobs }: { jobs: KeyJob[] }) {
  if (!jobs.length) return <p className="text-sm text-muted">{t`No key jobs yet.`}</p>;
  const labels = LABELS();
  return <div className="grid gap-2">{jobs.map(job => {
    const detail = progress(job);
    return <ListRow key={job.id}
      title={t`${ph({ jobLabel: jobLabels()[job.kind] })} · version ${ph({ fromVersion: job.from_version ?? "–" })} → ${ph({ toVersion: job.to_version })}`}
      meta={<Trans>started <RelativeTime date={job.started_at} inline exact /> · {detail}</Trans>}
      right={<StatusPill label={labels[job.status]} tone={TONES[job.status]} />} />;
  })}
  </div>;
}
