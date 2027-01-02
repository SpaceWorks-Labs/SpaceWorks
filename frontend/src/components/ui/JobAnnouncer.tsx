import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { jobRunning, jobStore, type TrayJob } from "./jobStore";
import { jobStatusLabel } from "./JobTray";
import { LiveStatus } from "./LiveStatus";

type Spoken = { id: number; text: string };
const FAILED = new Set(["failed"]);
const jobId = (job: TrayJob) => `${job.session ?? 0}:${job.key}`;

/**
 * aud-a11y-r4 lead: the job tray only speaks inside its own dialog, so staff did not hear a background job end.
 * Mounted once by the staff shell (the pill can be mounted twice). Each job is spoken once when it leaves a running
 * state, a failure as an alert. Jobs that had already ended when this mounted are not spoken, and a job tracked
 * again under the same key is spoken again when it ends.
 */
export function JobAnnouncer({ makerspaceId }: { makerspaceId: number }) {
  const all = useSyncExternalStore(jobStore.subscribe, jobStore.snapshot);
  const spoken = useRef<Set<string> | null>(null);
  const next = useRef(0);
  const [polite, setPolite] = useState<Spoken | null>(null);
  const [alert, setAlert] = useState<Spoken | null>(null);
  useEffect(() => {
    const jobs = all.filter(row => row.makerspaceId === makerspaceId || row.makerspaceId === 0);
    if (!spoken.current) {
      spoken.current = new Set(jobs.filter(row => !jobRunning(row.status)).map(jobId));
      return;
    }
    const done: TrayJob[] = [];
    for (const job of jobs) {
      if (jobRunning(job.status)) spoken.current.delete(jobId(job));
      else if (!spoken.current.has(jobId(job))) { spoken.current.add(jobId(job)); done.push(job); }
    }
    const say = (rows: TrayJob[]) => ({ id: ++next.current,
      text: rows.map(row => t`${ph({ label: row.label })}: ${ph({ jobStatusLabel: jobStatusLabel(row.status) })}`).join(". ") });
    const failed = done.filter(row => FAILED.has(row.status));
    const ended = done.filter(row => !FAILED.has(row.status));
    if (failed.length) setAlert(say(failed));
    if (ended.length) setPolite(say(ended));
  }, [all, makerspaceId]);
  return <>
    {polite ? <LiveStatus key={polite.id} className="sr-only">{polite.text}</LiveStatus> : null}
    {alert ? <LiveStatus key={alert.id} alert className="sr-only">{alert.text}</LiveStatus> : null}
  </>;
}
