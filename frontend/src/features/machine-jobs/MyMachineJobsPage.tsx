import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ListLayout } from "../../components/layouts";
import { ListRow, StatusPill } from "../../components/ui";
import { minutesLabel } from "../machine-service/ServiceRequestEta";
import { fetchMyJobs, jobKeys, MY_JOBS_PAGE_SIZE } from "./api";
import { MemberJobsShell, type MemberJobsContext } from "./MemberJobsShell";
import { etaWhen, FINISHED_LABELS, jobLabel, type MemberJob } from "./types";
import { isRetryable } from "../../lib/api/errors";
import { formatNumber } from "../../lib/format";

/** One line under the title: where the job stands in words, server values only. */
export function jobSummary(job: MemberJob, now = new Date(), timeZone?: string) {
  const parts = [job.machine_type_name];
  if (job.label === "in_queue" && job.position != null) {
    const position = formatNumber(job.position);
    parts.push(job.position <= 1 ? t`You're next` : t`#${position} in queue`);
  }
  if ((job.label === "in_queue" || job.label === "in_progress") && job.eta?.estimated_finish_at && job.eta.confidence !== "unavailable") {
    const estimate = etaWhen(job.eta.estimated_finish_at, now, minutesLabel, timeZone);
    parts.push(t`ready ${estimate}`);
  }
  if (job.label === "needs_changes") parts.push(t`Staff need something from you`);
  if (job.label === "quote_sent") parts.push(t`Quote waiting for your answer`);
  if (job.label === "ready_to_collect" && job.pickup_location) parts.push(t`Pick up at ${ph({ pickupLocation: job.pickup_location })}`);
  return parts.join(" · ");
}

function JobList({ context }: { context: MemberJobsContext }) {
  const [page, setPage] = useState(1);
  const jobs = useQuery({ queryKey: [...jobKeys.mine(context.makerspaceId), page], queryFn: () => fetchMyJobs(context.makerspaceId, page),
    enabled: context.ready && context.makerspaceId != null, retry: false,
    refetchInterval: current => (current.state.data?.results ?? []).some(job => !FINISHED_LABELS.has(job.label)) ? 90_000 : false });
  const rows = jobs.data?.results ?? [];
  const loadError = context.bootstrapFailure ?? jobs.error;
  // Jobs that need the member float to the top of their page; the server already orders newest first.
  const needsYou = (job: MemberJob) => ["needs_changes", "quote_sent", "awaiting_payment", "ready_to_collect"].includes(job.label) ? 0 : 1;
  const ordered = [...rows].sort((a, b) => needsYou(a) - needsYou(b));
  return <ListLayout header={{ eyebrow: t`Member area`, title: t`My machine jobs`, subtitle: t`Everything you've asked the space to make.`,
    primary: { label: t`Request a job`, href: context.path("machine-jobs/new") } }}
    state={context.bootstrapError || jobs.isError
      ? { status: "error", error: isRetryable(loadError) ? (t`Couldn't load your jobs. Try again.`) : (loadError instanceof Error ? loadError.message : t`This content is no longer available for your access.`), onRetry: context.bootstrapError ? context.onRetryBootstrap : isRetryable(loadError) ? () => { void jobs.refetch(); } : undefined }
      : !context.ready || jobs.isPending ? { status: "loading" } : { status: "ready" }}
    pagination={jobs.data && jobs.data.count > MY_JOBS_PAGE_SIZE ? { page, pageSize: MY_JOBS_PAGE_SIZE, count: jobs.data.count, onChange: setPage } : undefined}
    isEmpty={jobs.isSuccess && !rows.length}
    empty={{ message: t`No machine jobs yet. Send the space a file and it will show up here.`, action: { label: t`Request a job`, href: context.path("machine-jobs/new") } }}
    body={{ kind: "rows", rows: <ul className="grid gap-3">{ordered.map(job => {
      const label = jobLabel(job.label);
      return <li key={job.id}><ListRow title={job.title} href={context.path(`member/machine-jobs/${job.id}`)}
        identity={{ kind: "icon", icon: "Wrench", tone: "info" }} meta={jobSummary(job, new Date(), context.timeZone)}
        right={<StatusPill label={label.text} tone={label.tone} />} /></li>;
    })}</ul> }} />;
}

/** `member/machine-jobs`: the member's own jobs in this space, newest first. */
export function MyMachineJobsPage() {
  return <MemberJobsShell>{context => <JobList context={context} />}</MemberJobsShell>;
}
