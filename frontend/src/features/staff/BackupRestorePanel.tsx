import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJobSession, trackJob } from "../../components/ui/jobStore";

import {
  decideRestore,
  getBackupSettings,
  getRestore,
  issueBackupDownload,
  listDeploymentBackups,
  listRestores,
  requestDeploymentBackup,
  requestRestore,
  updateBackupSettings,
  type BackupArchive,
} from "./backupApi";
import { useState } from "react";
import { SettingsLayout } from "../../components/layouts";
import { ErrorText } from "../../components/ui";
import { toast } from "../../components/ui/toastStore";
import { adminQueryState } from "./adminPresentation";
import { ArchiveDisclosure, BackupArchiveRows } from "./BackupArchiveRows";
import { BackupScheduleSettings } from "./BackupScheduleSettings";
import { BackupRestoreDialog } from "./BackupRestoreDialog";
import { RestoreDecision } from "./RestoreDecision";
import { BackupStatusCard } from "./panels/DashboardArchiveStatus";
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";
export { RestoreDecision } from "./RestoreDecision";

import { getPlatformDashboard } from "./platformMonitoringApi";
import { SpaceBackupSection } from "./SpaceBackupSection";
import { BackupScheduleView } from "./BackupScheduleView";
import { getBackupSchedule } from "./spaceRestoreApi";
import { DeploymentNotices } from "../deployment/DeploymentNotices";
import { SelfHostMoveCard } from "./SelfHostMoveCard";
import { UploadPauseNotice } from "./UploadPauseNotice";
import { isRetryable } from "../../lib/api/errors";
import { actionErrorText } from "./platformSpaces/ActionDialog";

/**
 * `makerspaceId` is the space whose console tab this is. The platform's Data & recovery page
 * opens it with none: the superadmin picks the whole platform or one space in the scope picker.
 */
export function BackupRestorePanel({ makerspaceId, isSuperadmin }: { makerspaceId?: number; isSuperadmin: boolean }) {
  const runtime = useQuery({ queryKey: ["platform-dashboard"], queryFn: getPlatformDashboard, enabled: isSuperadmin });
  const deploymentInfo = runtime.data?.deployment;
  const hostControls = isSuperadmin && deploymentInfo?.mode === "host";
  const client = useQueryClient();
  const [restoreOpen, setRestoreOpen] = useState(false);
  // One flow for both scopes (#111 SEAMLESS): the whole platform, or one space.
  const [scope, setScope] = useState<"platform" | number>("platform");
  const schedule = useQuery({ queryKey: ["backup-schedule"], queryFn: getBackupSchedule, enabled: isSuperadmin });
  const deploymentKey = ["deployment-backups"];
  const deployment = useQuery({ queryKey: deploymentKey, queryFn: listDeploymentBackups, enabled: hostControls, refetchInterval: pollArchives });
  const settings = useQuery({ queryKey: ["backup-settings"], queryFn: getBackupSettings, enabled: hostControls });
  const restores = useQuery({ queryKey: ["restore-operations"], queryFn: listRestores, enabled: hostControls, refetchInterval: 3000 });
  const activeRestore = restores.data?.find((row) => !["completed", "failed", "aborted", "restored_quarantined"].includes(row.stage));
  const restoreDetail = useQuery({ queryKey: ["restore-operation", activeRestore?.id], queryFn: () => getRestore(activeRestore!.id), enabled: Boolean(activeRestore), refetchInterval: 1000 });
  const createDeployment = useMutation({ onMutate: getJobSession, mutationFn: requestDeploymentBackup, onSuccess: (job, _variables, session) => { trackJob({ key: `backup:${job.id}`, label: t`Deployment backup`, makerspaceId: 0, status: job.status, endpoint: "/admin/platform/backups", collectionId: job.id }, session); return client.invalidateQueries({ queryKey: deploymentKey }); } });
  const saveSettings = useMutation({ mutationFn: updateBackupSettings, onSuccess: (data) => { client.setQueryData(["backup-settings"], data); toast(t`Backup settings saved.`); } });
  const download = useMutation({ mutationFn: issueBackupDownload, onSuccess: ({ url }) => startDownload(requireUrl(safeStorageUrl(url), t`The download address is invalid.`)) });
  const startRestore = useMutation({ mutationFn: ({ archive, kind }: { archive: string; kind: "rollback_in_place" | "disaster" }) => requestRestore(archive, kind), onSuccess: () => { setRestoreOpen(false); return client.invalidateQueries({ queryKey: ["restore-operations"] }); } });
  const decision = useMutation({ mutationFn: ({ id, value }: { id: string; value: "proceed" | "reset" | "abort" }) => decideRestore(id, value), onSuccess: () => client.invalidateQueries({ queryKey: ["restore-operations"] }) });

  const available = (deployment.data ?? []).filter(row => row.status === "available");
  const primary = hostControls && scope === "platform" ? { label: t`Create full deployment archive`, onClick: () => createDeployment.mutate(), pending: createDeployment.isPending, pendingLabel: t`Requesting…` } : undefined;
  return <>
    <SettingsLayout header={{ title: t`Backup & restore`, subtitle: t`Keep encrypted copies of your space and review every restore before it changes live data.`, primary }}
      state={{ status: "ready" }} sections={[
        ...(isSuperadmin && runtime.isError ? [{ id: "deployment-status", title: t`Deployment information`, rows: <ErrorText resource={t`deployment information`} onRetry={isRetryable(runtime.error) ? () => { void runtime.refetch(); } : undefined} /> }] : []),
        // Managers no longer request or download archives (owner decision #111 Q2): the
        // superadmin backs up and restores; a manager reads the last backup and keeps their
        // own copy through data export.
        ...(!isSuperadmin && makerspaceId !== undefined ? [{ id: "this-space", title: t`This space`, rows: <div className="grid gap-3">
          <BackupStatusCard makerspaceId={makerspaceId} />
          <p className="text-sm text-muted">{t`The platform backs up and restores this space. For your own copy of its data, use Data export.`}</p>
        </div> }] : []),
        ...(!isSuperadmin && makerspaceId !== undefined ? [{ id: "self-host-move", title: t`Move to your own server`, rows: <SelfHostMoveCard makerspaceId={makerspaceId} /> }] : []),
        ...(isSuperadmin ? [{ id: "scope", title: t`What to back up or restore`, rows: <div className="grid gap-2"><label className="grid gap-2 text-sm">{t`Scope`}<select className="desk-input max-w-full" value={String(scope)} onChange={event => setScope(event.target.value === "platform" ? "platform" : Number(event.target.value))}>
            <option value="platform">{t`Whole platform`}</option>
            {(schedule.data?.spaces ?? []).map(space => <option key={space.makerspace_id} value={space.makerspace_id}>{t`One space: ${ph({ spaceName: space.name })}`}</option>)}
          </select></label><UploadPauseNotice minutes={schedule.data?.upload_pause_minutes} wholeServer={scope === "platform" || schedule.data?.one_space_pause === "server"} /></div> }] : []),
        ...(isSuperadmin && scope !== "platform" ? [{ id: "space", title: t`This space's restore points`, rows: <SpaceBackupSection key={scope} makerspaceId={scope} /> }] : []),
        ...(isSuperadmin ? [{ id: "schedule", title: t`Schedule`, rows: <BackupScheduleView onPickSpace={setScope} /> }] : []),
        ...(deploymentInfo?.mode === "managed" && scope === "platform" ? [{ id: "managed-deployment", title: t`Deployment recovery`, rows: <DeploymentNotices data={deploymentInfo} /> }] : []),
        ...(hostControls && scope === "platform" ? [{ id: "deployment", title: t`Whole platform`, rows: <div className="grid gap-4">
          <ArchiveDisclosure deployment />
          <p className="text-sm text-muted">{t`One space from a whole-platform backup: restore via host command (see docs). It becomes a restore point of that space here.`}</p>
          <BackupQuery query={settings} resource={t`backup settings`}>{settings.data ? <BackupScheduleSettings deployment={deploymentInfo} key={makerspaceId ?? "platform"} data={settings.data} pending={saveSettings.isPending} onSave={(value, onSaved) => saveSettings.mutate(value, { onSuccess: onSaved })} /> : null}</BackupQuery>
          {saveSettings.error ? <ErrorText message={actionErrorText(saveSettings.error)} /> : null}
          <BackupQuery query={deployment} resource={t`deployment backups`}><BackupArchiveRows rows={deployment.data ?? []} onDownload={id => download.mutate(id)} downloading={download.isPending ? download.variables : undefined} /></BackupQuery>
          {createDeployment.error ? <ErrorText message={actionErrorText(createDeployment.error)} /> : null}
          {restoreDetail.data ? <RestoreDecision operation={restoreDetail.data} pending={decision.isPending} onDecide={value => decision.mutate({ id: restoreDetail.data!.id, value })} /> : null}
          {restores.isError ? <ErrorText resource={t`restore operations`} onRetry={isRetryable(restores.error) ? () => { void restores.refetch(); } : undefined} /> : null}
          {restoreDetail.isError ? <ErrorText resource={t`restore report`} onRetry={isRetryable(restoreDetail.error) ? () => { void restoreDetail.refetch(); } : undefined} /> : null}
          {decision.error ? <ErrorText message={actionErrorText(decision.error)} /> : null}
        </div> }] : []),
        ...(download.error ? [{ id: "download-error", title: t`Download`, rows: <ErrorText message={actionErrorText(download.error)} /> }] : []),
      ]} danger={hostControls && scope === "platform" ? [{ title: t`Restore from a backup`, consequence: t`A restore replaces live deployment data. Review the archive and recovery kind before starting.`,
        action: { label: t`Restore from a backup…`, onClick: () => setRestoreOpen(true), disabled: !available.length, disabledReason: t`Create a full deployment archive before restoring.` } }] : []} />
    {hostControls && restoreOpen ? <BackupRestoreDialog archives={available} pending={startRestore.isPending} error={startRestore.error} onCancel={() => setRestoreOpen(false)} onRestore={(archive, kind) => startRestore.mutate({ archive, kind })} /> : null}
  </>;
}

import { QueryContent } from "../../components/layouts/LayoutFrame";
import type { ReactNode } from "react";
import { startDownload } from "../../lib/unsavedWork";
function BackupQuery({ query, resource, children }: { query: Parameters<typeof adminQueryState>[0]; resource: string; children: ReactNode }) {
  return <QueryContent state={adminQueryState(query, resource)}>{children}</QueryContent>;
}
function pollArchives(query: { state: { data?: BackupArchive[] } }) { return query.state.data?.some(row => row.status === "pending" || row.status === "running" || row.status === "promoting") ? 2000 : false; }
