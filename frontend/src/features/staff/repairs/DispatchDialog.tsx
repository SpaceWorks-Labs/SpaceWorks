import { ph, plural, t } from "@lingui/core/macro";
import { useState, type ReactNode } from "react";

import { Modal } from "../../../components/ui";
import { CHANNEL_LABELS, type Channel, type Technician } from "../technicians/techniciansApi";
import { useIssueStep, type IssueDetail } from "./repairsApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { StructuredApiError } from "../../../lib/api/errors";

/** The newest message per technician and channel is still waiting, or left without an answer: it may (still) arrive. */
function mayArrive(issue: IssueDetail, contactId: number) {
  const newest = new Map<string, IssueDetail["dispatches"][number]>();
  for (const row of issue.dispatches) {
    if (row.contact_id === contactId && (newest.get(row.channel)?.id ?? 0) < row.id) newest.set(row.channel, row);
  }
  return [...newest.values()].some(row => row.status === "queued" || row.status === "sending" || row.failure_code === "email_pending");
}

/**
 * Pick the technicians to send this issue to (#98); the area's defaults come pre-ticked.
 * Each goes out by email plus every chat channel they chose AND opted in to. Notify only:
 * nothing in the message asks them to click anything.
 */
export function DispatchDialog({ issue, technicians, loadError, onClose }: { issue: IssueDetail; technicians: Technician[]; loadError?: ReactNode; onClose: () => void }) {
  const step = useIssueStep(issue.id);
  const live = technicians.filter(row => !row.is_archived);
  const [chosen, setPicked] = useState<number[]>(issue.default_contact_ids);
  // The list may arrive after the dialog opened (screens-04-r3 F4): only people on it count as picked.
  const picked = chosen.filter(id => live.some(row => row.id === id));
  const [note, setNote] = useState("");
  const [again, setAgain] = useState(false);
  const toggle = (id: number) => setPicked(current => current.includes(id) ? current.filter(row => row !== id) : [...current, id]);
  const reach = (row: Technician) => (row.channels as Channel[]).filter(channel => row.consent[channel]).map(channel => CHANNEL_LABELS()[channel]);
  const unsure = live.filter(row => picked.includes(row.id) && mayArrive(issue, row.id)).map(row => row.name).join(", ");
  // The server asks too, for a message sent since this dialog opened.
  const asked = Boolean(unsure) || (step.error instanceof StructuredApiError && step.error.code === "send_may_repeat");
  return <Modal open title={t`Send to technicians`} onClose={onClose}>
    <form className="grid gap-3" onSubmit={event => {
      event.preventDefault();
      if (picked.length) step.mutate({ step: "dispatch", body: { contact_ids: picked, note: note.trim(), ...(asked && again ? { send_again: true } : {}) } }, { onSuccess: onClose });
    }}>
      {live.length ? <fieldset className="grid gap-2"><legend className="eyebrow mb-1">{t`Technicians`}</legend>
        {live.map(row => <label key={row.id} className="flex min-h-11 items-start gap-3 rounded-xl border border-line p-3 text-sm">
          <input type="checkbox" className="mt-1" checked={picked.includes(row.id)} onChange={() => toggle(row.id)} />
          <span><span className="font-semibold">{row.name}</span>
            <span className="block text-muted">{row.kind === "in_house" ? t`In-house` : t`Contractor`} · {reach(row).join(", ") || t`No channel yet`}</span></span>
        </label>)}
      </fieldset> : loadError ? null : <p className="text-sm text-muted">{t`No technicians yet. Add them under Technicians.`}</p>}
      {loadError}
      <label className="eyebrow grid gap-1">{t`Note for them (optional)`}<textarea className="desk-input min-h-20" maxLength={500}
        value={note} onChange={event => setNote(event.target.value)} /></label>
      <p className="text-sm text-muted">{t`Chat channels need the technician's one-time opt-in. Every send is recorded on this issue.`}</p>
      {asked ? <label className="flex min-h-11 items-start gap-3 rounded-xl border border-line p-3 text-sm">
        <input type="checkbox" className="mt-1" checked={again} onChange={event => setAgain(event.target.checked)} />
        <span><span className="font-semibold">{t({ id: "staff.repairs.send.again", message: "Send it again anyway" })}</span>
          {unsure ? <span className="block text-muted">{t({ id: "staff.repairs.send.again_reason", message: `An earlier message to ${ph({ names: unsure })} is still waiting or may have arrived. Ask them first.` })}</span> : null}</span>
      </label> : null}
      {step.error ? <p role="alert" className="text-sm text-danger">{step.error.message}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!picked.length || step.isPending || (asked && !again)}>
          {step.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : (picked.length ? plural(ph({ pickedCount: picked.length }), { one: "Send to # technician", other: "Send to # technicians" }) : t`Send to technicians`)}</button>
      </div>
    </form>
  </Modal>;
}
