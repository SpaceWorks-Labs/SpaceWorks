import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { Callout, ConfirmDialog, ListRow, RelativeTime } from "../../components/ui";
import { readEvidence } from "./offlineQueueStore";
import { unsyncedCommands, type LocalCommand, type OfflineQueue } from "./offlineQueueTypes";
import { kioskOperationLabel, recordedMeanwhile, replayFailureLabel } from "./replayRecoveryGuidance";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** PIN-screen notice for a kept expired queue (decision 2128): nothing is lost, it waits for staff. */
export function UnsavedHandoversNotice({ count }: { count: number }) {
  return <Callout size="panel" tone="danger"
    lead={plural(count, { one: "# handover was not saved.", other: "# handovers were not saved." })}
    body={t`They did not reach the server before this shift's offline time ran out or the server stopped accepting it. Their photos are still on this device. Unlock the station and start an operator shift to record them.`} />;
}

/** Kept handover lists the station did not open by itself (several shifts, or one left after a lock): the operator
 *  picks which one to record (persona-fx-lending-r2 F3). */
export function KeptHandoverLists({ queues, onPick }: { queues: OfflineQueue[]; onPick: (scope: string) => void }) {
  return <section className="grid gap-3" aria-label={t`Handovers kept on this device`}>
    <UnsavedHandoversNotice count={queues.reduce((sum, queue) => sum + unsyncedCommands(queue).length, 0)} />
    <ul className="grid gap-3">{queues.map((queue) => {
      const count = unsyncedCommands(queue).length;
      const first = unsyncedCommands(queue)[0]?.envelope.client_created_at;
      return <li key={queue.scope}><ListRow title={plural(count, { one: "# handover not saved", other: "# handovers not saved" })}
        meta={first ? <RelativeTime date={first} exact inline /> : undefined}
        right={<button type="button" className="desk-button" onClick={() => onPick(queue.scope)}>{t`Record them`}</button>} /></li>;
    })}</ul>
  </section>;
}

/** After unlock: each handover that never reached the server, in task language, so the operator
 *  can record it online and then clear it. Only this explicit clear deletes the kept photos. */
export function KioskUnsavedHandovers({ queue, onDiscard, onUsePhoto }: {
  queue: OfflineQueue; onDiscard: () => Promise<void>;
  /** Hands a kept photo, in memory, to the online handover's photo step; absent while no online handover is open. */
  onUsePhoto?: (photo: File) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const commands = unsyncedCommands(queue);
  async function discard() {
    setPending(true); setError(null);
    try { await onDiscard(); setConfirming(false); }
    catch (failure) { setError(failure); }
    finally { setPending(false); }
  }
  return <section className="grid gap-4" aria-label={t`Handovers that were not saved`}>
    <UnsavedHandoversNotice count={commands.length} />
    <p className="text-sm text-muted">{t`For each one: if it happened, load the request below and record it now with a photo and remark. If it did not happen, leave it. Then clear the list.`}</p>
    <ul className="grid gap-3">{commands.map((command) => <li key={command.envelope.client_command_id}>
      <UnsavedRow queue={queue} command={command} onUsePhoto={onUsePhoto} />
    </li>)}</ul>
    <div><button type="button" className="desk-button-danger-outline" onClick={() => setConfirming(true)}>{t`Clear these handovers from this device`}</button></div>
    <ConfirmDialog open={confirming} tone="danger" safePrimary pending={pending} error={error}
      title={t`Clear the handovers that were not saved?`}
      message={t`Do this only after each one is recorded online or you know it did not happen. Their photos are deleted from this device and cannot be recovered.`}
      confirmLabel={t`Clear from this device`} cancelLabel={t`Keep them`}
      onConfirm={() => { void discard(); }} onCancel={() => setConfirming(false)} />
  </section>;
}

function UnsavedRow({ queue, command, onUsePhoto }: { queue: OfflineQueue; command: LocalCommand; onUsePhoto?: (photo: File) => void }) {
  const work = queue.works.find((item) => item.id === command.workPackageId)?.work;
  const [photo, setPhoto] = useState<string | null>(null);
  const [photoError, setPhotoError] = useState(false);
  const [used, setUsed] = useState(false);
  useEffect(() => () => { if (photo) URL.revokeObjectURL(photo); }, [photo]);
  // Evidence never leaves the encrypted store as a file on this shared device (persona-fx-lending-r2 F2): it goes
  // in memory to the online photo step, which uploads it through the normal presigned staging upload.
  async function use() {
    if (!command.evidenceRecordId || !onUsePhoto) return;
    try {
      const bytes = await readEvidence(queue.scope, command.evidenceRecordId);
      const type = command.envelope.evidence?.content_type ?? "image/jpeg";
      onUsePhoto(new File([bytes], `handover-${command.envelope.sequence}.${type.split("/")[1] ?? "jpg"}`, { type }));
      setUsed(true);
    } catch { setPhotoError(true); }
  }
  const payload = command.envelope.payload as { remark?: string; notes?: string };
  const remark = (payload.remark ?? payload.notes ?? "").trim();
  const items = work?.lines.map((line) => line.label).join(", ");
  async function show() {
    if (!command.evidenceRecordId) return;
    try {
      const bytes = await readEvidence(queue.scope, command.evidenceRecordId);
      setPhoto(URL.createObjectURL(new Blob([bytes], { type: command.envelope.evidence?.content_type })));
    } catch { setPhotoError(true); }
  }
  return <div className="grid gap-2">
    <ListRow title={t`${ph({ kioskOperationLabel: kioskOperationLabel(command.envelope.kind) })} · ${ph({ displayLabel: work?.display_label ?? t`Unknown handover` })}`}
      meta={<span>{command.status === "failed" && command.lastFailure ? `${replayFailureLabel(command.lastFailure)} · ` : ""}
        {t`Borrower: ${ph({ personDisplay: work?.person_display || t`not recorded` })}`}{items ? t` · Items: ${items}` : ""}{" · "}
        <RelativeTime date={command.envelope.client_created_at} exact inline /></span>}
      right={command.evidenceRecordId && !photo ? <button type="button" className="desk-button" onClick={() => { void show(); }}>{t`Show photo`}</button> : undefined} />
    {command.status === "failed" && recordedMeanwhile(command.lastFailure) ? <p className="text-sm font-semibold">
      {t({ id: "offline423.check_first", message: "Something was recorded for this already. Check what is recorded before you record this one." })}
    </p> : null}
    {remark ? <p className="text-sm">{t`Remark: ${remark}`}</p> : null}
    {photoError ? <p className="text-sm text-danger" role="alert">{t`The photo could not be opened on this device.`}</p> : null}
    {photo ? <img src={photo} alt={t`Photo taken for this handover`} className="max-h-64 w-auto rounded-lg" /> : null}
    {command.evidenceRecordId && onUsePhoto ? <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="desk-button w-fit" onClick={() => { void use(); }}>{t`Use this photo`}</button>
      <LiveStatus className="text-sm text-muted">{used ? t`The photo is in the handover form. Load the request there to record it.` : ""}</LiveStatus>
    </div> : null}
  </div>;
}
