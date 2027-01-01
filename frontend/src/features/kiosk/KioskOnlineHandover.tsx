import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Callout, ListRow, ResultPanel, StatusPill } from "../../components/ui";
import { requestStatusLabel } from "../../components/ui/StatusStepper";
import { FlowLayout } from "../../components/layouts";

import { EvidenceUpload } from "../staff/panels/EvidenceUpload";
import { KitChecklistCapture, useSuppliedKitChecklist } from "../inventory/KitChecklist";
import {
  kioskOperationError, loadWorkPackage, outcomeUnknown,
  prepareEvidence,
  runOnlineCommand,
  type KioskLease,
  type KioskWorkPackage,
} from "./kioskApi";
import { BoxArt } from "../../components/BoxSpinner";
import { readTypedNumber } from "../../lib/typedNumber";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { KioskReturnLines } from "./KioskReturnLines";
import { KioskToolLabels, toolLabelsReason } from "./KioskToolLabels";
import { countedReturn, kitForReturn, labelsNeededFor, linesStillOut, shownOutstanding, type ReturnCounts } from "./kioskReturns";
import { StructuredApiError } from "../../lib/api";

type Sent = { kind: string; payload: object; done: string };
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
  // line-web-04b-r5: the request number is read whole; "1.5" or "12a" is named at the box and loads nothing, never cut to digits.
  const typedRequest = readTypedNumber(requestId);
  const requestErrorId = useId();
  const [work, setWork] = useState<KioskWorkPackage | null>(null);
  const [boxCode, setBoxCode] = useState("");
  const [remark, setRemark] = useState("");
  const [{ session: captureSession, id: evidenceId }, setEvidence] = useState({ session: 0, id: null as number | null });
  const [toolLabels, setToolLabels] = useState<string[]>([]);
  const [counts, setCounts] = useState<ReturnCounts>({});
  // `finished`: the request is done, so Next clears the desk for the next borrower (screens-09 F19).
  const [message, setMessage] = useState<{ text: string; finished: boolean } | null>(null);
  // The answer to this command was lost: nothing else can be sent for the request until the server says what it recorded.
  const [unknown, setUnknown] = useState<Sent | null>(null);
  const returnKey = useRef({ work: "", key: "" });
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

  async function load(id: number, checking = false) {
    setLoadingWork(true); setError(null);
    try {
      const loaded = await loadWorkPackage(token, lease.lease_token, "reviewed_request", id);
      setWork(loaded); setToolLabels([]); setCounts({});
      setEvidence(current => ({ session: current.session + 1, id: null }));
      await onWorkLoaded?.(loaded);
      return true;
    }
    catch (failure) {
      if (checking && outcomeUnknown(failure)) return false; // still not known: keep the request and ask again
      setWork(null); setUnknown(null); setError(kioskOperationError(failure, t`That request is not available to this Station.`));
      return false;
    }
    finally { setLoadingWork(false); }
  }

  function submitLoad(event: FormEvent) {
    event.preventDefault();
    if (loadingWork || running || typedRequest.state !== "number") return;
    setMessage(null); setUnknown(null);
    setRemark(""); setBoxCode("");
    void load(typedRequest.value);
  }

  // One key per return: kept while the request shows the same counts, so a second try is still the same return, also
  // with a new photo. Once something was recorded, the counts differ and the next return gets its own key.
  function keyForReturn(current: KioskWorkPackage) {
    const state = `${current.id}/${current.lines.map(line => line.returned).join()}`;
    if (returnKey.current.work !== state) returnKey.current = { work: state, key: crypto.randomUUID() };
    return returnKey.current.key;
  }

  async function run(kind: string, payload: object, done: string) {
    if (!work || running || loadingWork) return;
    setRunning(kind); setError(null);
    const command = { request_id: work.id, ...payload };
    try {
      await (kind === "reviewed_return" ? runOnlineCommand(token, lease.lease_token, kind, command, keyForReturn(work))
        : runOnlineCommand(token, lease.lease_token, kind, command));
      setUnknown(null);
      setMessage({ text: done, finished: kind !== "assign_box" }); setRemark(""); setBoxCode(""); setPhoto(null);
      await load(work.id);
    } catch (failure) {
      if (outcomeUnknown(failure)) { setUnknown({ kind, payload, done }); return; }
      // The form comes back without its photo step's state, so it asks for the photo again.
      if (unknown) { setUnknown(null); setEvidence(current => ({ session: current.session + 1, id: null })); }
      setError(kioskOperationError(failure, t`The handover was refused. Check the box, photo and remark.`));
      // Old numbers: show the current ones and keep the photo, remark and counts (decision 2434).
      if (failure instanceof StructuredApiError && failure.code === "return_numbers_changed") {
        void loadWorkPackage(token, lease.lease_token, "reviewed_request", work.id).then(setWork).catch(() => undefined);
      }
    } finally { setRunning(null); }
  }

  // A return is sent again as it was, under the same key. A box or an issue shows in the request itself.
  async function checkOutcome() {
    if (!unknown || !work || running || loadingWork) return;
    if (unknown.kind === "reviewed_return") return run(unknown.kind, unknown.payload, unknown.done);
    if (await load(work.id, true)) setUnknown(null);
  }

  const canIssue = work?.status === "accepted" && Boolean(work.box) && allowed.has("reviewed_issue");
  const canReturn = returning && allowed.has("reviewed_return");
  const labelsNeeded = canIssue ? labelsNeededFor(work) : 0;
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
      <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm"><span id={`${requestErrorId}-label`}>{t`Request number`}</span><input ref={requestField} className="desk-input w-full tabular-nums" inputMode="numeric" required value={requestId}
        aria-labelledby={`${requestErrorId}-label`} aria-invalid={typedRequest.state === "unreadable" || undefined} aria-describedby={typedRequest.state === "unreadable" ? requestErrorId : undefined}
        onChange={(event) => setRequestId(event.target.value)} />
        {typedRequest.state === "unreadable" ? <span id={requestErrorId} className="text-xs text-danger">{t`Enter a whole number.`}</span> : null}</label>
      <button className="desk-button-brand" type="submit" disabled={typedRequest.state !== "number" || loadingWork || Boolean(running)}>{loadingWork ? <><BoxArt size={16} mono />{t`Loading…`}</> : t`Load request`}</button>
    </form>
    {photo && !work ? <LiveStatus className="text-sm text-muted">{t`The saved photo will be used for the request you load.`}</LiveStatus> : null}
    {work ? <section className="grid gap-3" aria-label={work.display_label}>
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="title-panel">{work.display_label}</h2><StatusPill label={requestStatusLabel(work.status)} tone="accent" /></div>
      <p className="text-sm text-muted">{work.person_display || t`Requester`}{work.box ? t` · box ${ph({ box: work.box })}` : ""}</p>
      <div className="grid gap-3">{work.lines.map(line => <ListRow key={line.item_id} title={line.label} right={<span className="text-sm tabular-nums">{t`${ph({ returned: line.returned })} / ${ph({ quantity: line.quantity })} returned`}</span>} />)}</div>
      {unknown ? <div role="alert"><Callout size="panel" tone="warn" lead={t`The answer from the server was lost.`}
        body={t`This may already be recorded. Check before you do anything else with this request.`}
        action={{ label: t`Check what was recorded`, pending: Boolean(running) || loadingWork, pendingLabel: t`Checking…`, onClick: () => { void checkOutcome(); } }} /></div> : null}
      {!unknown && work.status === "accepted" && !work.box && allowed.has("assign_box") ? <FlowLayout presentation="kiosk"
        state={{ status: "ready" }} title={t`Assign a box`} current="box" steps={[{ key: "box", label: t`Box`, state: "current" }]}
        pending={loadingWork || Boolean(running)}
        onCancel={cancel} footer={{ next: { label: t`Assign box`, pending: Boolean(running), pendingLabel: t`Assigning…`, disabled: loadingWork,
          onClick: () => actionForm.current?.requestSubmit() } }} work={<form ref={actionForm} className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); void run("assign_box", { box_code: boxCode.trim() }, t`Box assigned.`); }}>
        <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm">{t`Box code`}<input className="desk-input w-full tabular-nums" required value={boxCode} onChange={(event) => setBoxCode(event.target.value)} /></label>
        <button type="submit" hidden aria-hidden="true" tabIndex={-1} disabled={Boolean(running)} />
      </form>} /> : null}
      {!unknown && (canIssue || canReturn) ? <FlowLayout presentation="kiosk" state={{ status: "ready" }} title={canIssue ? t`Issue items` : t`Return items`}
        pending={loadingWork || Boolean(running)}
        current="evidence" steps={[{ key: "evidence", label: t`Photo and remarks`, state: "current" }]}
        onCancel={cancel} footer={{ next: { label: canIssue ? t`Issue items` : t`Return items`, pending: Boolean(running),
          pendingLabel: canIssue ? t`Issuing…` : t`Returning…`, disabled: loadingWork || Boolean(blockedReason), disabledReason: blockedReason,
          onClick: () => actionForm.current?.requestSubmit() } }} work={<form ref={actionForm} className="grid gap-3" onSubmit={(event) => {
        event.preventDefault();
        if (blockedReason) return;
        if (canIssue) void run("reviewed_issue", { evidence_id: evidenceId, remark, asset_qr_payloads: toolLabels, rejects: [], kit_checklist: kits.counts }, t`Issued.`);
        else if (counted) void run("reviewed_return", { evidence_id: evidenceId, remark, box_code: boxCode.trim(), resolutions: counted.resolutions, kit_checklist: kits.counts, ...shownOutstanding(work, stillOut) }, t`Returned.`);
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
