import { t } from "@lingui/core/macro";
import { useRef, useState, type FormEvent } from "react";
import { Callout } from "../../components/ui";
import { FlowLayout } from "../../components/layouts";
import { CameraCapture } from "../../components/ui/CameraCapture";
import { enqueueCommand } from "./offlineQueueStore";
import { normalizeEvidence } from "./offlineEvidence";
import { registerKioskSync } from "./useKioskQueue";
import { captureClosed, type OfflineQueue } from "./offlineQueueTypes";
import type { ReplayEnvelope } from "./kioskReplayApi";
import { KioskQueueStatus } from "./KioskQueueStatus";
import { kioskOperationLabel } from "./replayRecoveryGuidance";
import { KitChecklistCapture, useSuppliedKitChecklist } from "../inventory/KitChecklist";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { KioskReturnLines } from "./KioskReturnLines";
import { KioskToolLabels } from "./KioskToolLabels";
import { offlineBlankText, offlineRefusal } from "./offlineHandoverRules";
import { countedReturn, kitForReturn, labelsNeededFor, linesStillOut, shownOutstanding, type ReturnCounts } from "./kioskReturns";

export function KioskOfflineHandover({ queue, onChange, retry, acknowledge }: {
  queue: OfflineQueue; onChange: (queue: OfflineQueue) => void; retry: () => void; acknowledge: () => void;
}) {
  const [selected, setSelected] = useState(queue.works[0]?.id ?? "");
  const [kind, setKind] = useState<ReplayEnvelope["kind"]>("assign_box");
  const [box, setBox] = useState("");
  const [remark, setRemark] = useState("");
  const [toolLabels, setToolLabels] = useState<string[]>([]);
  const [counts, setCounts] = useState<ReturnCounts>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [camera, setCamera] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [captureSession, setCaptureSession] = useState(0);
  const captureForm = useRef<HTMLFormElement>(null);
  const loaded = queue.works.find((item) => item.id === selected);
  const work = loaded?.work;
  const allowed = queue.lease.permitted_operations;
  const choices: ReplayEnvelope["kind"][] = work?.kind === "direct_loan" ? ["direct_return"] : ["assign_box", "reviewed_issue", "reviewed_return"];
  const operation = choices.includes(kind) ? kind : choices[0];
  const returning = operation.endsWith("return");
  const queued = queue.commands.filter(item => item.workPackageId === loaded?.id);
  const stillOut = returning ? linesStillOut(work, queued) : [];
  const counted = countedReturn(stillOut, counts);
  // A direct loan of only a container has no lines to count.
  const nothingToCount = operation === "direct_return" && !work?.lines.length;
  const kitParts = operation === "assign_box" ? [] : returning && !nothingToCount ? kitForReturn(work?.kit_components ?? [], counted) : work?.kit_components ?? [];
  const labelsNeeded = operation === "reviewed_issue" ? labelsNeededFor(work) : 0;
  const kits = useSuppliedKitChecklist(kitParts ?? [], `${selected}/${operation}/${captureSession}`);

  function resetCapture() {
    setPhoto(null); setBox(""); setRemark(""); setToolLabels([]); setCounts({}); setError(null);
    setCaptureSession(value => value + 1);
  }

  async function capture(event: FormEvent) {
    event.preventDefault();
    if (!loaded || !work || busy || blockedReason || captureClosed(queue)) return;
    setBusy(true); setError(null);
    try {
      const image = operation === "assign_box" ? undefined : photo ? await normalizeEvidence(photo, work.evidence_max_bytes) : undefined;
      const identity = { version: 1 as const, client_command_id: crypto.randomUUID(), aggregate_id: loaded.aggregateId,
        sequence: 1, client_created_at: new Date().toISOString() };
      const evidence = image ? { evidence_type: returning ? "return" as const : "issue" as const,
        content_type: image.type, size_bytes: image.size } : undefined;
      const payload = operation === "assign_box" ? { request_id: work.id, box_code: box.trim() }
        : operation === "reviewed_issue" ? { request_id: work.id, remark: remark.trim(),
          asset_qr_payloads: toolLabels, rejects: [] }
        : operation === "reviewed_return" ? { request_id: work.id, box_code: box.trim(), remark: remark.trim(),
          resolutions: counted?.resolutions ?? [], ...shownOutstanding(work, stillOut) }
        : { loan_id: work.id, notes: remark.trim(), qr_payload: box.trim(), resolutions: counted?.resolutions ?? [],
          ...shownOutstanding(work, stillOut),
          // Without this flag the server refuses a direct return that leaves something out.
          ...(counted && !counted.everything ? { allow_partial: true } : {}) };
      const envelope = { ...identity, kind: operation,
        payload: operation === "assign_box" ? payload : { ...payload, kit_checklist: kits.counts },
        ...(evidence ? { evidence } : {}) } as ReplayEnvelope;
      onChange(await enqueueCommand(queue.scope, loaded.id, envelope, image));
      resetCapture();
      void registerKioskSync().catch(() => undefined);
      retry();
    } catch (failure) { setError(failure instanceof Error ? failure.message : t`Capture failed. Nothing was queued.`); }
    finally { setBusy(false); }
  }

  // New capture stops 10 minutes before the offline time runs out (decision 2128); queued work stays.
  const closed = captureClosed(queue);
  const blockedReason = closed ? t`Offline capture has stopped because this shift's offline time is almost over. Reconnect to record new handovers online.`
    : !allowed.includes(operation) ? t`Choose an allowed operation.`
    : offlineRefusal(operation, work, queued, toolLabels.length) ? offlineRefusal(operation, work, queued, toolLabels.length)
    : returning && !nothingToCount && !stillOut.length ? t`Everything on this handover is already recorded as returned.`
    : returning && !nothingToCount && !counted ? t`Enter how many of each item came back to continue.`
    : !kitParts ? t`Kit parts for a part return can only be counted online. Record everything as returned, or reconnect first.`
    : !kits.ready ? t`Check every kit part to continue.`
    : operation !== "assign_box" && !photo ? t`Add the evidence photo to continue.`
    : offlineBlankText(operation, box, remark);
  return <div className="grid gap-4">
    {closed ? <Callout size="panel" tone="danger" lead={t`Offline capture has stopped.`}
      body={t`This shift's offline time is almost over. Queued handovers stay on this device. Reconnect to record new handovers online.`} /> : null}
    <Callout size="panel" tone="warn" lead={t`Handovers stay encrypted on this device.`} body={t`Continue only a loaded handover. Work is queued until the server confirms it, and syncs when you reconnect.`} action={{ label: t`Retry now`, onClick: retry }} />
    <FlowLayout presentation="kiosk" state={{ status: "ready" }} title={t`Queue a handover`} current="capture"
      steps={[{ key: "capture", label: t`Capture handover`, state: "current" }]} pending={busy}
      onCancel={resetCapture}
      footer={{ next: { label: returning ? t`Queue return` : t`Queue handover`, pending: busy, pendingLabel: t`Encrypting capture…`,
        disabled: Boolean(blockedReason), disabledReason: blockedReason,
        onClick: () => captureForm.current?.requestSubmit() } }}
      error={error ? { size: "inline", tone: "danger", lead: error } : undefined}
      work={<form ref={captureForm} className="grid gap-3" onSubmit={capture}>
      <label className="grid gap-1 text-sm">{t`Loaded handover`}<select className="desk-input" value={selected} disabled={busy} onChange={(event) => { setSelected(event.target.value); resetCapture(); }}>
        {queue.works.map((item) => <option key={item.id} value={item.id}>{item.work.display_label}</option>)}
      </select></label>
      <label className="grid gap-1 text-sm">{t`Operation`}<select className="desk-input" value={operation} disabled={busy} onChange={(event) => { setKind(event.target.value as ReplayEnvelope["kind"]); setPhoto(null); setCounts({}); }}>
        {choices.map((choice) => <option key={choice} disabled={!allowed.includes(choice)} value={choice}>{kioskOperationLabel(choice)}</option>)}
      </select></label>
      {operation === "assign_box" || returning ? <label className="grid gap-1 text-sm">{t`Scan box or return QR`}<input className="desk-input code-text" required maxLength={operation === "direct_return" ? 64 : 32} value={box} disabled={busy} onChange={(event) => setBox(event.target.value)} /></label> : null}
      {returning ? <KioskReturnLines lines={stillOut} counts={counts} onChange={setCounts} disabled={busy} /> : null}
      {operation !== "assign_box" ? <>
        {labelsNeeded ? <KioskToolLabels key={selected} required={labelsNeeded} labels={toolLabels} onChange={setToolLabels} disabled={busy} /> : null}
        <label className="grid gap-1 text-sm">{t`Evidence photo`}<input key={`${selected}/${operation}/${photo ? "selected" : "empty"}`} type="file" accept="image/*" capture="environment" disabled={busy} onChange={(event) => setPhoto(event.target.files?.[0] ?? null)} /></label>
        {navigator.mediaDevices ? <button type="button" className="desk-button-brand" disabled={busy} onClick={() => setCamera(true)}>{t`Take evidence photo`}</button> : null}
        {photo ? <LiveStatus className="text-sm">{t`Photo selected; it will be normalized and encrypted with the command.`}</LiveStatus> : null}
        <label className="grid gap-1 text-sm">{t`Remark`}<input className="desk-input" required={returning} maxLength={2000} disabled={busy} value={remark} onChange={(event) => setRemark(event.target.value)} /></label>
        <KitChecklistCapture checklist={kits} />
      </> : null}
      {/* A blocked Queue button carries its own reason; this line only guides the steps it does not cover. */}
      {blockedReason ? null : <p className="text-sm text-muted">{t`Review the handover before queuing it.`}</p>}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} disabled={busy || Boolean(blockedReason)} />
    </form>} />
    <CameraCapture open={camera} onClose={() => setCamera(false)} onCapture={(file) => { setPhoto(file); setCamera(false); }} label={t`Handover evidence`} />
    <KioskQueueStatus queue={queue} retry={retry} acknowledge={acknowledge} />
  </div>;
}
