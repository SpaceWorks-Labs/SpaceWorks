import { t } from "@lingui/core/macro";
import { SettingsRow } from "../../components/ui";
import { DeploymentNotices } from "./DeploymentNotices";
import { FreeQuotaPanel } from "./FreeQuotaPanel";
import { dateLabel, QuotaCard } from "./QuotaCard";
import type { DeploymentSummary, TenantDeploymentSummary } from "./types";

/** Mount inside the existing AppShell settings/health layout after server authorization. */
export function DeploymentPanel({ data }: { data: DeploymentSummary | TenantDeploymentSummary }) {
  // The generated type names this field after the next regeneration of src/generated/api.ts.
  const serverVersion = "backend_version" in data && typeof data.backend_version === "string" ? data.backend_version : "";
  return <section className="grid gap-4" aria-label={t`Deployment`}>
    <h2 className="text-lg font-semibold text-ink">{t`Deployment`}</h2>
    <DeploymentNotices data={data} />
    {data.scope === "tenant" ? <>
      {data.profile === "free" && data.objects?.scope === "tenant" ? <QuotaCard label={t`Your makerspace’s object storage`} sample={data.objects} /> : null}
      {data.deployment_warning ? <p className="text-sm text-warn-ink">{t`The deployment needs operator attention. Requests or scheduled work may be delayed; contact your operator.`}</p> : null}
    </> : <>
      {/* UX-D (decision 1100): the web app and the API are separate builds, so each says its own version. */}
      <SettingsRow label={t`Version`}>
        {serverVersion ? <p>{t`Server: SpaceWorks ${serverVersion}`}</p> : null}
        <p>{t`SpaceWorks ${WEB_VERSION} (this web app's build)`}</p>
      </SettingsRow>
      <SettingsRow label={t`Launch mode`}>{launchModeText(data)}</SettingsRow>
      <SettingsRow label={t`Process and scheduler topology`}>{topologyLabel(data.topology)}</SettingsRow>
      <SettingsRow label={t`Database`}>{databaseText(data)}</SettingsRow>
      <SettingsRow label={t`Storage guarantees`}>{data.storage.length ? <ul className="grid gap-2">{data.storage.map((store, index) => <li key={index}>
        <p>{storeSummary(store)}</p>
        <details><summary className="min-h-11 cursor-pointer py-2 text-muted">{t`Details`}</summary><p>{storeGuarantees(store)}</p></details></li>)}</ul> : <p>{t`No storage guarantees have been verified.`}</p>}</SettingsRow>
      <SettingsRow label={t`Scanner policy`}>{data.scanner === "clamav" ? t`ClamAV (fails closed on scan failure)` : t`None`}</SettingsRow>
      <SettingsRow label={t`Worker heartbeat`}>
        <p>{workerStatus(data.worker_heartbeat?.state)}</p>
        {data.worker_heartbeat?.last_seen_at ? <p>{lastSeenText(data.worker_heartbeat.last_seen_at)}</p> : null}
      </SettingsRow>
      <SettingsRow label={t`Last successful work`}>
        {data.last_worker_success_at ? <p>{workerSuccessText(data.last_worker_success_at)}</p> : null}
        <p>{schedulerSuccessText(data.last_scheduler_success_at)}</p>
      </SettingsRow>
      {data.mode === "managed" ? <SettingsRow label={t`Provider recovery`}>
        <p>{recoveryText(data.provider_recovery)}</p>
        <p className="mt-2">{drillText(data.provider_recovery)}</p>
        <p className="mt-2">{recoveryReasonLabel(data.provider_recovery?.reason)}{" "}{t`Independent database and object recovery points may differ; escrow configuration and keys separately.`}</p>
        {safeRunbook(data.provider_recovery?.runbook_url) ? <a className="desk-link inline-flex min-h-11 items-center"
          href={data.provider_recovery?.runbook_url} target="_blank" rel="noreferrer">{t`Provider recovery runbook`}</a> : null}
      </SettingsRow> : null}
      <SettingsRow label={t`What backups can do here`}>{data.mode === "host" ? t`Supervised host recovery follows the configured host contract.` : t`Deployment archives and in-place restore require a host supervisor.`}
        <p className="mt-2">{data.portable_dump_available ? t`Portable makerspace export: Qualified; import into a fresh supervised target.` : t`Portable makerspace export: Unavailable on this deployment.`}</p>
        {!data.portable_dump_available ? <p className="mt-2">{dumpReasonLabel(data.portable_dump_reason)}</p> : null}
        <a className="desk-link mt-2 inline-flex min-h-11 items-center" href="https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/deploy/cloud-recovery.md" target="_blank" rel="noreferrer">{t`Recovery limitations and operator steps`}</a>
      </SettingsRow>
      {data.mode === "managed" ? <SettingsRow label={t`Platform updates`}>{t`Deploy through your cloud provider.`}</SettingsRow> : null}
      {data.profile === "free" && data.free_usage ? <FreeQuotaPanel usage={data.free_usage} /> : null}
    </>}
  </section>;
}

const WEB_VERSION = __SPACEWORKS_VERSION__;

function workerStatus(state?: NonNullable<DeploymentSummary["worker_heartbeat"]>["state"]) {
  switch (state) {
    case "live": return t`Worker recently seen`;
    case "stale": return t`Worker heartbeat is overdue`;
    case "never": return t`No worker heartbeat recorded`;
    case "unconfigured": return t`No separate worker configured`;
    default: return t`Worker heartbeat unavailable`;
  }
}

/** Plain words for the deployment's launch mode and profile (they were shown as raw codes). */
function modeLabel(mode: string) {
  return mode === "managed" ? t`Managed cloud` : mode === "host" ? t`Self-hosted server` : mode;
}
function profileLabel(profile: string) {
  return profile === "free" ? t`Free tier` : profile === "full" ? t`Full` : profile;
}

function topologyLabel(topology: string) {
  switch (topology) {
    case "host": return t`Host scheduler`;
    case "beat": return t`Celery Beat`;
    case "loop": return t`Scheduled task loop`;
    case "external": return t`External scheduler`;
    case "tick": return t`Scheduled HTTP trigger`;
    default: return t`Unknown`;
  }
}

function databaseTransportLabel(transport: string) {
  switch (transport) {
    case "direct": return t`Direct connection`;
    case "session": return t`Session pooler`;
    default: return t`Unknown`;
  }
}

function recoveryStatusLabel(status?: string) {
  switch (status) {
    case "verified": return t`Verified`;
    case "unavailable": return t`Unavailable`;
    case "failed": return t`Failed`;
    case "never": return t`Never verified`;
    default: return t`Unknown`;
  }
}

function recoveryReasonLabel(reason?: string) {
  return reason === "offline_drill_evidence_required" ? t`Evidence from an offline recovery drill is required.`
    : t`Verify your provider plan’s recovery configuration and complete an offline drill.`;
}

function dumpReasonLabel(reason?: string) {
  return reason === "qualification_required" ? t`This deployment must qualify for portable export.`
    : t`Direct/session maintenance, isolated scratch databases and capture proofs must pass before export.`;
}

/** What one storage target means for the operator, in plain words; the technical terms are under Details. */
function storeSummary(store: DeploymentSummary["storage"][number]) {
  const { label } = store;
  const size = store.upload === "post" ? t`a file that is too large is refused during the upload` : t`the size of a file is checked after the upload`;
  const history = store.versioned ? t`older versions of a file are kept` : t`older versions of a file are not kept`;
  return t`${label}: ${size}, and ${history}.`;
}

/** One storage target's guarantees as a single sentence, so a translation can reorder the parts. */
function storeGuarantees(store: DeploymentSummary["storage"][number]) {
  const upload = store.upload === "post" ? t`POST upload-time size policy` : t`PUT finalization-time size validation`;
  const versioning = store.versioned ? t`versioned` : t`unversioned`;
  const lock = store.object_lock ? t`Object Lock available.` : t`Object Lock unavailable.`;
  const { label } = store;
  return t`${label}: ${upload}; ${versioning}; ${lock}`;
}

// Named placeholders only (line-web-02-r2 F7, P2-F21): the catalogue carries `{transport}`, never `{0}`.
function launchModeText({ mode: modeCode, profile: profileCode }: DeploymentSummary) {
  const mode = modeLabel(modeCode);
  const profile = profileLabel(profileCode);
  return t`${mode} / ${profile}`;
}

function databaseText({ database_major: major, database_transport: transportCode }: DeploymentSummary) {
  const transport = databaseTransportLabel(transportCode);
  return t`PostgreSQL ${major}, ${transport}`;
}

function lastSeenText(at: string) {
  const seen = dateLabel(at);
  return t`Last seen ${seen}`;
}

function workerSuccessText(at: string) {
  const when = dateLabel(at);
  return t`Worker: ${when}.`;
}

function schedulerSuccessText(at: string | null) {
  const when = dateLabel(at);
  return t`Scheduler: ${when}.`;
}

function recoveryText(recovery: DeploymentSummary["provider_recovery"]) {
  const database = recoveryStatusLabel(recovery?.database_status);
  const objects = recoveryStatusLabel(recovery?.object_status);
  return t`Database backup/PITR: ${database}. Object recovery: ${objects}.`;
}

function drillText(recovery: DeploymentSummary["provider_recovery"]) {
  const drill = recoveryStatusLabel(recovery?.drill_status);
  const last = dateLabel(recovery?.last_drill_at ?? null);
  return t`Offline recovery drill: ${drill}. Last drill: ${last}.`;
}

function safeRunbook(value?: string) {
  try { const url = new URL(value ?? ""); return url.protocol === "https:" && !url.username && !url.password; }
  catch { return false; }
}
