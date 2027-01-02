import { ph, t } from "@lingui/core/macro";
import { useEffect, useState, type FormEvent } from "react";
import { staffRequest, StructuredApiError } from "../../lib/api";
import { requestStatusLabel } from "../../components/ui/StatusStepper";
import type { KioskBootstrap } from "./kioskApi";
import type { OfflineQueue } from "./offlineQueueTypes";
import { recoveryPath, type RecoveryReplay } from "./useKioskReplays";
import { listQueues, loadQueue } from "./offlineQueueStore";
import { replayQueue } from "./kioskReplayClient";
import { captureCorrection, loadCorrectiveWork } from "./replayCorrectionCapture";
import { KioskReplayDetail } from "./KioskReplayDetail";
import { alreadyEnteredConfirm, alreadyEnteredLabel, kioskCommandStatusLabel, recordedMeanwhile, replayGuidance } from "./replayRecoveryGuidance";
import { ActionControl, ErrorText } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { KioskReturnLines } from "./KioskReturnLines";
import { KioskToolLabels, toolLabelsReason } from "./KioskToolLabels";
import { KitChecklistCapture, useSuppliedKitChecklist } from "../inventory/KitChecklist";
import { countedReturn, kitForReturn, labelsNeededFor, linesStillOut, type ReturnCounts } from "./kioskReturns";

// Mounted only for ?recovery=<uuid>; ordinary kiosk flows need no query provider.
export function KioskReplayCorrection({ id, token, session, online, onQueueChange }: {
  id: string; token: string; session: KioskBootstrap; online: boolean; onQueueChange: (queue: OfflineQueue) => void;
}) {
  const [row, setRow] = useState<RecoveryReplay | null>(null);
  const [queue, setQueue] = useState<OfflineQueue | null>(null);
  const [box, setBox] = useState("");
  const [remark, setRemark] = useState("");
  const [assetQrs, setAssetQrs] = useState<string[]>([]);
  const [counts, setCounts] = useState<ReturnCounts>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<Error | null>(null);
  const [loadAttempt, retryLoad] = useState(0);
  const [linkReady, setLinkReady] = useState(false);

  useEffect(() => {
    let active = true;
    if (!online) return;
    setLoadError(null);
    void staffRequest<RecoveryReplay>(recoveryPath(id)).then((value) => { if (active) setRow(value); })
      .catch((failure: unknown) => { if (active) setLoadError(failure instanceof Error ? failure : new Error()); });
    void listQueues().then((states) => {
      const saved = states.find((state) => state.token === token && state.commands.some((cmd) => cmd.recoveryReplayId === id));
      if (active && saved) { setQueue(saved); onQueueChange(saved); }
    }).catch(() => undefined);
    return () => { active = false; };
  }, [id, token, online, onQueueChange, loadAttempt]);

  const work = queue?.works[0]?.work;
  const returning = Boolean(row?.operation_kind.endsWith("return"));
  const stillOut = linesStillOut(work);
  const counted = countedReturn(stillOut, counts);
  const uncounted = returning && stillOut.length > 0 && !counted;
  const labelsNeeded = row?.operation_kind === "reviewed_issue" ? labelsNeededFor(work) : 0;
  const kitParts = !row || row.operation_kind === "assign_box" ? []
    : returning && stillOut.length ? kitForReturn(work?.kit_components ?? [], counted) : work?.kit_components ?? [];
  const kits = useSuppliedKitChecklist(kitParts ?? [], `${id}/${work?.id}`);
  const blockedReason = uncounted ? t`Enter how many of each item came back to continue.`
    : toolLabelsReason(labelsNeeded, assetQrs.length) ?? (kits.ready ? undefined : t`Check every kit part to continue.`);
  const permissionFailure = loadError instanceof StructuredApiError && [401, 403].includes(loadError.status);
  const command = queue?.commands.find((item) => item.recoveryReplayId === id);
  const publishQueue = (current: OfflineQueue | null) => {
    setQueue(current);
    // The Station idle/reset contract must see newly queued corrections too.
    // Do not replace its prior failed scope with an empty new corrective shift.
    if (current?.commands.length) onQueueChange(current);
  };
  async function run(task: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await task(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : t`Correction was refused. The original remains unresolved.`); }
    finally { setBusy(false); }
  }
  async function replayAndReview(scope: string) {
    await replayQueue(scope);
    const current = await loadQueue(scope);
    publishQueue(current);
    const result = current?.commands.find((item) => item.recoveryReplayId === id)?.result;
    if (result?.state === "succeeded") setLinkReady(true);
  }
  async function capture(event: FormEvent) {
    event.preventDefault();
    if (!row || !queue || !work || busy || command || blockedReason) return;
    await run(async () => {
      const saved = await captureCorrection(queue, row, { box, remark, assetQrs, photo, counted, kitCounts: kits.counts });
      publishQueue(saved); setPhoto(null);
      await replayAndReview(saved.scope);
    });
  }

  return <section className="grid gap-3" aria-label={t`Failed handover recovery`}>
    <h2 className="title-section">{t`Failed handover recovery`}</h2>
    {!online ? <LiveStatus>{t`Reconnect to review and correct. Original failed evidence stays retained.`}</LiveStatus> : loadError ? <ErrorText
      message={permissionFailure ? t`Sign in with current handover permission to inspect this failure.` : t`Could not load the failed handover.`}
      onRetry={isRetryable(loadError) ? () => retryLoad(value => value + 1) : undefined} /> : !row ? <LogoLoader label={t`Loading retained failure…`} size={48} className="min-h-16 py-3" /> : <>
      <KioskReplayDetail key={row.id} row={row} />
      {!row.resolution_code ? <>
        <p className="text-sm">{recordedMeanwhile(row.failure_code) ? alreadyEnteredConfirm(row.failure_code)
          : t`Acknowledge only after verifying no physical change. Review records no inventory change.`}</p>
        <Acknowledge meanwhile={recordedMeanwhile(row.failure_code)} onConfirm={() => { void run(async () => { setRow(await staffRequest<RecoveryReplay>(`${recoveryPath(id)}resolve/`, {
          method: "POST", body: JSON.stringify({ resolution_code: "acknowledged_no_change" }),
        })); }); }} disabled={busy} />
        {!queue || (!work && !command) ? <button type="button" className="desk-button-primary" disabled={busy || !row.recovery_request_id && !row.recovery_loan_id}
          onClick={() => { void run(async () => { setQueue(await loadCorrectiveWork(token, session, row)); }); }}>{t`Start corrective shift and load current work`}</button> : work && !command ? <form className="grid gap-2" onSubmit={(event) => { void capture(event); }}>
          <p className="text-sm [overflow-wrap:anywhere]">{t`Current work: ${ph({ displayLabel: work.display_label })} · ${ph({ requestStatusLabel: requestStatusLabel(work.status) })}.`}</p>
          {returning ? <KioskReturnLines lines={stillOut} counts={counts} onChange={setCounts} disabled={busy} /> : null}
          {row.operation_kind === "assign_box" || row.operation_kind.endsWith("return") ? <label className="grid gap-1 text-sm">{t`Current box or return QR`}<input className="desk-input w-full" autoComplete="off" required value={box} onChange={(event) => setBox(event.target.value)} /></label> : null}
          {row.operation_kind !== "assign_box" ? <>
            <label className="grid gap-1 text-sm">{t`New correction photo`}<input className="desk-input w-full min-w-0" type="file" accept="image/*" required onChange={(event) => setPhoto(event.target.files?.[0] ?? null)} /></label>
            <label className="grid gap-1 text-sm">{t`Correction remark`}<input className="desk-input w-full" required={row.operation_kind.endsWith("return")} value={remark} onChange={(event) => setRemark(event.target.value)} /></label>
            {labelsNeeded ? <KioskToolLabels required={labelsNeeded} labels={assetQrs} onChange={setAssetQrs} disabled={busy} /> : null}
            <KitChecklistCapture checklist={kits} />
          </> : null}
          <ActionControl primary submit action={{ label: t`Capture fresh correction`, disabled: busy || Boolean(blockedReason), disabledReason: blockedReason }} />
        </form> : command ? <div className="grid gap-2 text-sm">
          <LiveStatus>{t`Correction status: ${ph({ kioskCommandStatusLabel: kioskCommandStatusLabel(command.status) })}.`}{command.lastFailure ? ` ${replayGuidance(command.lastFailure)}` : ""}</LiveStatus>
          <button type="button" className="desk-button-brand" disabled={busy} onClick={() => { void run(() => replayAndReview(queue.scope)); }}>{t`Check corrective replay`}</button>
          {linkReady || command.result?.state === "succeeded" ? <button type="button" className="desk-button-primary" disabled={busy} onClick={() => { void run(async () => {
            setRow(await staffRequest<RecoveryReplay>(`${recoveryPath(id)}resolve/`, { method: "POST",
              body: JSON.stringify({ resolution_code: "replaced_online", replacement_command_id: command.result?.replay_id }) }));
          }); }}>{t`Link successful correction`}</button> : null}
        </div> : null}
      </> : null}
    </>}
    {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
  </section>;
}

function Acknowledge({ meanwhile, onConfirm, disabled }: { meanwhile: boolean; onConfirm: () => void; disabled: boolean }) {
  const [confirm, setConfirm] = useState(false);
  return confirm ? <div className="grid gap-2">
    <p>{meanwhile ? t({ id: "offline423.already_sure", message: "Confirm that this is already recorded." })
      : t`Confirm you inspected the failed handover and verified no physical change occurred.`}</p>
    <button type="button" className="desk-button-primary" disabled={disabled} onClick={onConfirm}>{meanwhile ? alreadyEnteredLabel() : t`Record no-change review`}</button>
    <button type="button" className="desk-button-brand" disabled={disabled} onClick={() => setConfirm(false)}>{t`Cancel review`}</button>
  </div> : <button type="button" className="desk-button-brand" onClick={() => setConfirm(true)}>{meanwhile ? alreadyEnteredLabel() : t`Acknowledge — no change occurred`}</button>;
}
