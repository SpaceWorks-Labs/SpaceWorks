import { useStepBackPage } from "../../lib/useStepBackPage";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../staff/StaffListContext";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, PagePager, StatusPill } from "../../components/ui";
import { formatDate, knownZone } from "../../lib/format";
import { accessKeys, listAccess, revokeAccess, type AccessStatus, type MachineAccessGrant } from "./api";
import { MachineAccessGrantForm, type AccessTarget } from "./MachineAccessGrantForm";
import { RevokeAccessDialog } from "./RevokeAccessDialog";
import { LogoLoader } from "../../components/LogoLoader";

const everyMachineOf = (typeName: string | null) => { const label = typeName ?? ""; return t`Every ${label} machine`; };

const statusLabel = (status: AccessStatus) => status === "live" ? t`Has access` : status === "expired" ? t`Expired` : t`Revoked`;
const targetName = (row: MachineAccessGrant) => row.machine_name ?? everyMachineOf(row.machine_type_name);

/** Other live grants on this page that still admit the member where `row` did (decision 2137 warning). */
function stillThrough(row: MachineAccessGrant | null, rows: MachineAccessGrant[], targets: AccessTarget) {
  if (!row || row.status !== "live") return [];
  const typeOf = (machine: number | null) => targets.machines.find(entry => entry.id === machine)?.machine_type ?? null;
  const covered = row.machine !== null ? { machines: [row.machine], type: typeOf(row.machine) } : { machines: [], type: row.machine_type };
  return rows.filter(other => other.id !== row.id && other.member === row.member && other.status === "live" && (
    (other.machine === null && other.machine_type !== null && other.machine_type === covered.type)
    || (other.machine !== null && (covered.machines.includes(other.machine) || (row.machine === null && typeOf(other.machine) === covered.type)))
  )).map(targetName);
}

/** Who may use which machine (decision 319). Staff-only; a Machine Manager sees only their own machine scope. */
type PanelProps = {
  makerspaceId: number; targets: AccessTarget; machineId?: number; machineTypeId?: number; memberId?: number;
  preselected?: { user_id: number; name: string }[]; showForm?: boolean;
};

export function MachineAccessPanel(props: PanelProps) {
  const { makerspaceId, machineId, machineTypeId, memberId } = props;
  return <ScopedMachineAccessPanel key={`${makerspaceId}/${machineId}/${machineTypeId}/${memberId}`} {...props} />;
}

function ScopedMachineAccessPanel({ makerspaceId, targets, machineId, machineTypeId, memberId, preselected, showForm = true }: PanelProps) {
  const client = useQueryClient();
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone); // an end day is the space's (space-clock-r3 F1)
  const [status, setStatus] = useState<AccessStatus | "all">("live");
  const [page, setPage] = useState(1);
  const [convertedOnly, setConvertedOnly] = useState(false);
  const [revoking, setRevoking] = useState<MachineAccessGrant | null>(null);
  const filters = { machineId, machineTypeId, memberId, status, page, ...(convertedOnly ? { source: "migration" as const } : {}) };
  const rows = useQuery({ queryKey: accessKeys.list(makerspaceId, filters), queryFn: () => listAccess(makerspaceId, filters) });
  useStepBackPage(rows, page, setPage);
  const revoke = useMutation({ mutationFn: ({ row, reason }: { row: MachineAccessGrant; reason: string }) => revokeAccess(row.id, reason),
    onSuccess: async () => { setRevoking(null); await client.invalidateQueries({ queryKey: accessKeys.all(makerspaceId) }); } });
  const emptyMessage = convertedOnly ? t`No carried-over access matches these filters.`
    : status === "expired" ? t`No expired access.`
    : status === "revoked" ? t`No access has been revoked.`
    : showForm ? t`No access grants here. Give access to a member below.` : t`No access grants here.`;
  const fixed = machineId ? `machine:${machineId}` : machineTypeId ? `type:${machineTypeId}` : undefined;
  return <section className="grid gap-3" aria-label={t`Machine access`}>
    <div className="flex flex-wrap items-end justify-between gap-2">
      <div><h3 className="title-panel">{t`Machine access`}</h3>
        <p className="text-sm text-muted">{t`Members can use a machine only when the machine's manager has given them access, unless the machine is open to all members.`}</p></div>
      <label className="grid gap-1 text-sm">{t`Show`}<select className="desk-input" value={status} onChange={event => { setStatus(event.target.value as AccessStatus | "all"); setPage(1); }}>
        <option value="live">{t`Has access`}</option><option value="expired">{t`Expired`}</option><option value="revoked">{t`Revoked`}</option><option value="all">{t`Everything`}</option></select></label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={convertedOnly} onChange={event => { setConvertedOnly(event.target.checked); setPage(1); }} />
        {t`Only access carried over at the upgrade (review these)`}</label>
    </div>
    {rows.isLoading ? <LogoLoader label={t`Loading machine access…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.isSuccess && !rows.data?.count ? <EmptyState message={emptyMessage} /> : null}
    <ul className="grid gap-2">{(rows.data?.results ?? []).map(row => <li key={row.id} className="grid gap-1 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2"><strong>{row.member_name}</strong>
        <span className="flex flex-wrap gap-1">{row.source === "migration" ? <StatusPill label={t`Carried over`} tone="info" /> : null}
          {machineId && row.machine === null ? <StatusPill label={t({ id: "machineAccess.viaType", message: "Via type" })} tone="info" /> : null}
          <StatusPill label={statusLabel(row.status)} tone={row.status === "live" ? "success" : "warn"} /></span></div>
      <p className="text-muted">{targetName(row)} · {t`Given ${ph({ grantedAt: formatDate(row.granted_at) })}`}{row.granted_by_name ? t` by ${ph({ grantedByName: row.granted_by_name })}` : ""} · {row.expires_at ? t`Ends ${ph({ expiresAt: formatDate(row.expires_at, { dateStyle: "medium", timeZone: spaceZone }) })}` : t`No end date`}</p>
      {row.note ? <p>{row.note}</p> : null}
      {row.status !== "revoked" && row.can_revoke !== false ? <div><button className="desk-button-danger min-h-11" disabled={revoke.isPending} onClick={() => setRevoking(row)}>{t`Revoke access`}</button></div> : null}
    </li>)}</ul>
    {rows.data ? <PagePager page={page} setPage={setPage} count={rows.data.count} next={rows.data.next} disabled={rows.isFetching} /> : null}
    {rows.error instanceof Error ? <p role="alert" className="text-sm text-danger">{rows.error.message}</p> : null}
    {revoke.error instanceof Error && !revoking ? <p role="alert" className="text-sm text-danger">{revoke.error.message}</p> : null}
    {showForm ? <MachineAccessGrantForm makerspaceId={makerspaceId} targets={targets} fixed={fixed} preselected={preselected} /> : null}
    <RevokeAccessDialog key={revoking?.id ?? "none"} grant={revoking} stillThrough={stillThrough(revoking, rows.data?.results ?? [], targets)}
      pending={revoke.isPending} error={revoke.error} onConfirm={reason => { if (revoking) revoke.mutate({ row: revoking, reason }); }}
      onCancel={() => { revoke.reset(); setRevoking(null); }} />
  </section>;
}
