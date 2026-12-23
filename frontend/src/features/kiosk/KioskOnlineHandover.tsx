import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ListRow, ResultPanel, StatusPill } from "../../components/ui";
import { requestStatusLabel } from "../../components/ui/StatusStepper";
import { FlowLayout } from "../../components/layouts";

import { EvidenceUpload } from "../staff/panels/EvidenceUpload";
import { KitChecklistCapture, useSuppliedKitChecklist } from "../inventory/KitChecklist";
import {
  kioskOperationError, loadWorkPackage,
  prepareEvidence,
  runOnlineCommand,
  type KioskLease,
  type KioskWorkPackage,
} from "./kioskApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { KioskReturnLines } from "./KioskReturnLines";
import { KioskToolLabels, toolLabelsReason } from "./KioskToolLabels";
import { countedReturn, kitForReturn, linesStillOut, type ReturnCounts } from "./kioskReturns";

type Props = { token: string; lease: KioskLease; makerspaceId: number;
  onWorkLoaded?: (work: KioskWorkPackage) => Promise<void>;
  /** A kept offline photo handed over in memory (persona-fx-lending-r2 F2); used by the next photo step. */
  initialPhoto?: File | null };

// Online reviewed-request handover: load the minimal work package, then assign a box,
// issue or return through the lease-checked command route. Evidence goes straight to
// object storage via the kiosk presign; the server promotes it inside the workflow.
export function KioskOnlineHandover({ token, lease, makerspaceId, onWorkLoaded, initialPhoto }: Props) {
  const [loadingWork, setLoadingWork] = useState(false);
  const [running, setRunning] = useState<string | null>(null);
  const [requestId, setRequestId] = useState("");
  const [work, setWork] = useState<KioskWorkPackage | null>(null);
  const [boxCode, setBoxCode] = useState("");
  const [remark, setRemark] = useState("");
  const [{ session: captureSession, id: evidenceId }, setEvidence] = useState({ session: 0, id: null as number | null });
  const [toolLabels, setToolLabels] = useState<string[]>([]);
  const [counts, setCounts] = useState<ReturnCounts>({});
  // `finished`: the request is done, so Next clears the desk for the next borrower (screens-09 F19).
  const [message, setMessage] = useState<{ text: string; finished: boolean } | null>(null);
  const requestField = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const actionForm = useRef<HTMLFormElement>(null);
  const [photo, setPhoto] = useState<File | null>(initialPhoto ?? null);
  useEffect(() => { setPhoto(initialPhoto ?? null); }, [initialPhoto]);
  const stillOut = linesStillOut(work ?? undefined);
  const counted = countedReturn(stillOut, counts);
  const returning = work?.status === "issued" || work?.status === "partially_returned";
  const kitParts = returning ? kitForReturn(work?.kit_components ?? [], counted) : work?.kit_components ?? [];
  const kits = useSuppliedKitChecklist(kitParts ?? [], `${work?.id}/${work?.status}/${captureSession}`);
  const allowed = new Set(lease.permitted_operations);
  const presign = (body: object) => prepareEvidence(token, lease.lease_token, body);

  async function load(id: number) {
    setLoadingWork(true); setError(null);
    try {
      const loaded = await loadWorkPackage(token, lease.lease_token, "reviewed_request", id);
      setWork(loaded); setToolLabels([]); setCounts({});
      setEvidence(current => ({ session: current.session + 1, id: null }));
      await onWorkLoaded?.(loaded);
    }
    catch (failure) { setWork(null); setError(kioskOperationError(failure, t`That request is not available to this Station.`)); }
    finally { setLoadingWork(false); }
  }

  function submitLoad(event: FormEvent) {
    event.preventDefault();
    if (loadingWork || running) return;
    setMessage(null);
    setRemark(""); setBoxCode("");
    void load(Number(requestId));
  }

  async function run(kind: string, payload: object, done: string) {
    if (!work || running || loadingWork) return;
    setRunning(kind); setError(null);
    try {
      await runOnlineCommand(token, lease.lease_token, kind, { request_id: work.id, ...payload });
      setMessage({ text: done, finished: kind !== "assign_box" }); setRemark(""); setBoxCode(""); setPhoto(null);
      await load(work.id);
    } catch (failure) { setError(kioskOperationError(failure, t`The handover was refused. Check the box, photo and remark.`)); }
    finally { setRunning(null); }
  }

  const canIssue = work?.status === "accepted" && Boolean(work.box) && allowed.has("reviewed_issue");
  const canReturn = returning && allowed.has("reviewed_return");
  const labelsNeeded = canIssue ? work.lines.reduce((sum, line) => sum + (line.requires_asset_qr ? line.quantity : 0), 0) : 0;
  const blockedReason = (canIssue ? toolLabelsReason(labelsNeeded, toolLabels.length)
    : !counted ? t`Enter how many of each item came back to continue.`
    : !kitParts ? t`Load this request again to count its kit parts.` : undefined)
    ?? (evidenceId === null ? (canIssue ? t`Add the issue photo to continue.` : t`Add the return photo and a return remark to continue.`)
      : !kits.ready ? t`Check every kit part to continue.` : undefined);
  const cancel = () => { setWork(null); setEvidence(current => ({ session: current.session + 1, id: null })); setBoxCode(""); setRemark(""); setToolLabels([]); setCounts({}); };
  function next() {
    if (message?.finished) { cancel(); setRequestId(""); requestField.current?.focus(); }
    setMessage(null);
  }

  return <div className="grid gap-4">
    <form className="flex flex-wrap items-end gap-3" onSubmit={submitLoad}>
      <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm">{t`Request number`}<input ref={requestField} className="desk-input w-full tabular-nums" inputMode="numeric" required value={requestId} onChange={(event) => setRequestId(event.target.value.replace(/\D/g, ""))} /></label>
      <button className="desk-button-brand" type="submit" disabled={!requestId || loadingWork || Boolean(running)}>{loadingWork ? <><BoxArt size={16} mono />{t`Loading…`}</> : t`Load request`}</button>
    </form>
    {photo && !work ? <LiveStatus className="text-sm text-muted">{t`The saved photo will be used for the request you load.`}</LiveStatus> : null}
    {work ? <section className="grid gap-3" aria-label={work.display_label}>
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="title-panel">{work.display_label}</h2><StatusPill label={requestStatusLabel(work.status)} tone="accent" /></div>
      <p className="text-sm text-muted">{work.person_display || t`Requester`}{work.box ? t` · box ${ph({ box: work.box })}` : ""}</p>
      <div className="grid gap-3">{work.lines.map(line => <ListRow key={line.item_id} title={line.label} right={<span className="text-sm tabular-nums">{t`${ph({ returned: line.returned })} / ${ph({ quantity: line.quantity })} returned`}</span>} />)}</div>
      {work.status === "accepted" && !work.box && allowed.has("assign_box") ? <FlowLayout presentation="kiosk"
        state={{ status: "ready" }} title={t`Assign a box`} current="box" steps={[{ key: "box", label: t`Box`, state: "current" }]}
        pending={loadingWork || Boolean(running)}
        onCancel={cancel} footer={{ next: { label: t`Assign box`, pending: Boolean(running), pendingLabel: t`Assigning…`, disabled: loadingWork,
          onClick: () => actionForm.current?.requestSubmit() } }} work={<form ref={actionForm} className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); void run("assign_box", { box_code: boxCode.trim() }, t`Box assigned.`); }}>
        <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm">{t`Box code`}<input className="desk-input w-full tabular-nums" required value={boxCode} onChange={(event) => setBoxCode(event.target.value)} /></label>
        <button type="submit" hidden aria-hidden="true" tabIndex={-1} disabled={Boolean(running)} />
      </form>} /> : null}
      {canIssue || canReturn ? <FlowLayout presentation="kiosk" state={{ status: "ready" }} title={canIssue ? t`Issue items` : t`Return items`}
        pending={loadingWork || Boolean(running)}
        current="evidence" steps={[{ key: "evidence", label: t`Photo and remarks`, state: "current" }]}
        onCancel={cancel} footer={{ next: { label: canIssue ? t`Issue items` : t`Return items`, pending: Boolean(running),
          pendingLabel: canIssue ? t`Issuing…` : t`Returning…`, disabled: loadingWork || Boolean(blockedReason), disabledReason: blockedReason,
          onClick: () => actionForm.current?.requestSubmit() } }} work={<form ref={actionForm} className="grid gap-3" onSubmit={(event) => {
        event.preventDefault();
        if (blockedReason) return;
        if (canIssue) void run("reviewed_issue", { evidence_id: evidenceId, remark, asset_qr_payloads: toolLabels, rejects: [], kit_checklist: kits.counts }, t`Issued.`);
        else if (counted) void run("reviewed_return", { evidence_id: evidenceId, remark, box_code: boxCode.trim(), resolutions: counted.resolutions, kit_checklist: kits.counts }, t`Returned.`);
      }}>
        {labelsNeeded ? <KioskToolLabels required={labelsNeeded} labels={toolLabels} onChange={setToolLabels} disabled={loadingWork || Boolean(running)} /> : null}
        {canReturn ? <KioskReturnLines lines={stillOut} counts={counts} onChange={setCounts} disabled={loadingWork || Boolean(running)} /> : null}
        <EvidenceUpload key={captureSession} disabled={loadingWork || Boolean(running)} makerspaceId={makerspaceId} evidenceType={canIssue ? "issue" : "return"} label={canIssue ? t`Issue photo` : t`Return photo`} presign={presign} initialFile={photo}
          onUploaded={id => setEvidence(current => current.session === captureSession ? { session: captureSession, id } : current)} />
        {canReturn ? <label className="grid gap-1 text-sm">{t`Scan the box`}<input className="desk-input tabular-nums" required value={boxCode} onChange={(event) => setBoxCode(event.target.value)} /></label> : null}
        <label className="grid gap-1 text-sm">{t`Remark`}<input className="desk-input" required={canReturn} value={remark} onChange={(event) => setRemark(event.target.value)} /></label>
        <KitChecklistCapture checklist={kits} />
        {/* While blocked, the Issue/Return button carries the reason; this line only confirms the next step. */}
        {!blockedReason ? <p className="text-sm text-muted">{t`Review the details before confirming this handover.`}</p> : null}
        <button type="submit" hidden aria-hidden="true" tabIndex={-1} disabled={Boolean(blockedReason) || Boolean(running)} />
      </form>} /> : null}
    </section> : null}
    {message ? <ResultPanel tone="success" title={message.text} summary={t`The handover is recorded.`} next={{ label: message.finished ? t`Next` : t`Continue`, onClick: next }} /> : null}
    {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
  </div>;
}
