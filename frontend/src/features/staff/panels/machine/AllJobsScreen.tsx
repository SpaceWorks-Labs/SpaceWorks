import { ph, t } from "@lingui/core/macro";
import { useSearchParams } from "react-router-dom";

import { ListLayout } from "../../../../components/layouts";
import { ListRow, PagePager, StatusBadge } from "../../../../components/ui";
import type { MachineServiceRequest } from "../../../../generated/api";
import { formatDate } from "../../../../lib/format";
import { useDebouncedValue } from "../../../../lib/useDebouncedValue";
import type { Paginated } from "../../../../lib/usePaginatedQuery";
import { useUrlListState } from "../../../../lib/useUrlListState";
import type { Machine } from "../../machinesApi";
import { opsQueryState } from "../../opsPresentation";
import { SavedViewsMenu } from "../../SavedViewsMenu";
import { useStaffGet } from "../shared";
import { jobStatusLabel, matchesServiceStatus, serviceStatusFilters, serviceQueueStatusKeys, serviceStatusParam, serviceTabCount, type ServiceJobCounts } from "./ServiceConsoleSections";

const NO_FILTERS = { status: "active", machine: "", member: "", q: "" };
const NOT_ASSIGNED = "none";

const machineOf = (job: MachineServiceRequest) => job.assigned_machine ?? job.machine ?? null;

type Group = { key: string; label: string; machines: { key: string; label: string; jobs: MachineServiceRequest[] }[]; count: number };

/** Jobs grouped by machine type, then by machine (decision 241); unassigned jobs sit last in their type. */
export function groupJobs(jobs: MachineServiceRequest[], machines: Machine[]): Group[] {
  const typeNames = new Map(machines.map(row => [row.machine_type.slug, row.machine_type.name]));
  const groups = new Map<string, Map<string, { label: string; jobs: MachineServiceRequest[] }>>();
  for (const job of jobs) {
    const typeKey = job.machine_type || NOT_ASSIGNED;
    const machine = machineOf(job);
    const machineKey = machine ? String(machine.id) : NOT_ASSIGNED;
    const byMachine = groups.get(typeKey) ?? new Map();
    groups.set(typeKey, byMachine);
    const bucket = byMachine.get(machineKey) ?? { label: machine?.name ?? t`No machine yet`, jobs: [] };
    bucket.jobs.push(job);
    byMachine.set(machineKey, bucket);
  }
  return [...groups.entries()].map(([key, byMachine]) => {
    const rows = [...byMachine.entries()].map(([machineKey, bucket]) => ({ key: machineKey, ...bucket }))
      .sort((a, b) => (a.key === NOT_ASSIGNED ? 1 : b.key === NOT_ASSIGNED ? -1 : a.label.localeCompare(b.label)));
    return { key, label: typeNames.get(key) ?? (key === NOT_ASSIGNED ? t`No machine type` : key), machines: rows,
      count: rows.reduce((total, row) => total + row.jobs.length, 0) };
  }).sort((a, b) => a.label.localeCompare(b.label));
}

/** Every job across the machine types this person manages (A15), filtered by status, machine and member. */
export function AllJobsScreen({ makerspaceId, machines, onBack }: { makerspaceId: number; machines: Machine[]; onBack: () => void }) {
  const [, setParams] = useSearchParams();
  const list = useUrlListState({ ...NO_FILTERS, page: "1" }, "jobs_");
  const filters = list.values;
  // An unknown `jobs_status` (a typo, an old link or saved view) opens the Active tab rather than a 400
  // (paged-lists-r2 F3).
  const status = serviceQueueStatusKeys.includes(filters.status) ? filters.status : "active";
  // The job list is paged (24 a page, newest first, decision 2096). Status, machine, member and search are
  // sent to the server, which narrows every page and counts each status tab (paged-lists-r1 F1); a filter
  // change starts again at page 1 (`setFilter` resets the page).
  const term = useDebouncedValue(filters.q.trim());
  const params = new URLSearchParams({ counts: "true", page: String(list.page) });
  const statusParam = serviceStatusParam(status);
  if (statusParam) params.set("status", statusParam);
  if (filters.machine) params.set("job_machine", filters.machine);
  if (filters.member) params.set("requester", filters.member);
  if (term) params.set("q", term);
  const jobs = useStaffGet<Paginated<MachineServiceRequest> & { counts?: ServiceJobCounts; search_incomplete?: boolean }>(
    ["machine-service-requests", makerspaceId, "all", status, filters.machine, filters.member, term, list.page],
    `/admin/makerspaces/${makerspaceId}/machine-service/requests?${params.toString().replace(/%2C/g, ",")}`);
  const rows = jobs.data?.results ?? [];
  // Member choices: the members on this page (search reaches any member on any page).
  const members = new Map(rows.map(job => [String(job.requester?.id ?? ""), job.requester_name || job.requester?.display || ""]));
  members.delete("");
  const visible = rows.filter(job => matchesServiceStatus(status, job.status));
  const tabs = serviceStatusFilters().map(item => ({ key: item.key, label: item.label, count: serviceTabCount(jobs.data?.counts, item.key) }));
  const groups = groupJobs(visible, machines);
  const active = [filters.machine, filters.member, filters.q].filter(Boolean).length;
  // Outside the list body, so the pager stays reachable whatever the page holds.
  const pager = <PagePager page={list.page} setPage={list.setPage} count={jobs.data?.count} next={jobs.data?.next} disabled={jobs.isFetching} />;
  const open = (id: number) => setParams(current => { const next = new URLSearchParams(current); next.set("job", String(id)); return next; });
  return <ListLayout header={{ title: t`All jobs`, subtitle: t`Jobs on every machine type you look after, grouped by type and machine.`,
    secondary: { label: t`All machines`, onClick: onBack } }}
    // paged-lists-r3 F1: the server could not check every job whose requester name matches, so say so above
    // the list (r4), where it shows even when the search leaves no rows.
    callout={jobs.data?.search_incomplete ? { size: "inline", tone: "warn", role: "status",
      lead: t`Too many jobs match this name to check them all, so some may be missing. Try the job number or the member's username.` } : undefined}
    tabs={tabs} activeTab={status} onTabChange={key => list.setFilter("status", key)}
    filters={{ search: { label: t`Search jobs`, placeholder: t`Title, member or job number`, value: filters.q, onChange: value => list.setFilter("q", value) },
      activeCount: active, onClear: () => list.update({ ...NO_FILTERS, status }),
      views: <SavedViewsMenu makerspaceId={makerspaceId} entity="machine_jobs" state={list.values} onRestore={list.restore} />,
      controls: <div className="grid gap-3">
        <label className="eyebrow grid gap-1">{t`Machine`}<select className="desk-input" value={filters.machine} onChange={event => list.setFilter("machine", event.target.value)}>
          <option value="">{t`All machines`}</option><option value={NOT_ASSIGNED}>{t`No machine yet`}</option>
          {machines.map(row => <option key={row.id} value={row.id}>{`${row.name} (${row.machine_type.name})`}</option>)}</select></label>
        <label className="eyebrow grid gap-1">{t`Member`}<select className="desk-input" value={filters.member} onChange={event => list.setFilter("member", event.target.value)}>
          <option value="">{t`All members`}</option>
          {[...members.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      </div> }}
    filtered={active > 0 || (status !== "all" && (jobs.data?.counts?.total ?? 0) > 0)} state={opsQueryState(jobs, "jobs")} isEmpty={!visible.length}
    empty={{ message: t`No jobs yet. New requests land here.` }}
    filteredEmpty={active > 0 ? { message: t`No jobs match these filters.`, action: { label: t`Clear filters`, onClick: () => list.update({ ...NO_FILTERS, status }) } }
      : { message: t`No jobs in this queue right now.`, action: status !== "all" ? { label: t`Show all jobs`, onClick: () => list.setFilter("status", "all") } : undefined }}
    body={{ kind: "rows", rows: groups.map(group => <details key={group.key} open className="rounded-xl border border-line bg-panel p-3">
      <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
        <span className="title-section">{group.label}</span><span className="text-sm text-muted tabular-nums">{t`Jobs: ${ph({ groupCount: group.count })}`}</span></summary>
      <div className="mt-3 grid gap-4">{group.machines.map(machine => <section key={machine.key} aria-label={machine.label} className="grid gap-2">
        <h3 className="text-sm font-semibold text-ink">{machine.label} <span className="font-normal text-muted">· {machine.jobs.length}</span></h3>
        {machine.jobs.map(job => <ListRow key={job.id} title={job.title} onClick={() => open(job.id)}
          meta={[job.requester_name || job.requester?.display, job.created_at ? formatDate(job.created_at) : ""].filter(Boolean).join(" · ")}
          right={<StatusBadge status={job.status} label={jobStatusLabel(job.status)} />} />)}
      </section>)}</div>
    </details>) }} detail={pager} />;
}
