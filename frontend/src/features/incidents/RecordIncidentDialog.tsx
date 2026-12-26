import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock, Field, Modal } from "../../components/ui";
import { placeFieldErrors } from "../../lib/api/errors";
import { AREA_LABELS, incidentErrorMessage, options, useRecordIncident, type Incident, type IncidentArea } from "./api";
import { draftBody, emptyDraft, IncidentFields, LINK_KEYS, linksReadable } from "./IncidentFields";
import { BoxArt } from "../../components/BoxSpinner";
import { useSubjectOptions } from "../staff/repairs/subjectsApi";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** Staff record an incident or near miss. The area follows what it links to unless chosen here. */
export function RecordIncidentDialog({ makerspaceId, onClose, onRecorded }: {
  makerspaceId: number; onClose: () => void; onRecorded: (incident: Incident) => void;
}) {
  const record = useRecordIncident(makerspaceId);
  const [draft, setDraft] = useState(emptyDraft);
  const [area, setArea] = useState<IncidentArea | "">("");
  const [involved, setInvolved] = useState("");
  useUnsavedWork(involved !== "");
  const ready = Boolean(draft.title.trim() && draft.severity) && linksReadable(draft);
  // persona-fx-machines F13: pick by name from the scoped staff lists, not by database number.
  const machines = useSubjectOptions(makerspaceId, "machine");
  const rooms = useSubjectOptions(makerspaceId, "bookable_space");
  // UX-B: a 400 sits on the field it names; anything else (and every other refusal) stays in the alert.
  const placed = placeFieldErrors(record.error, ["kind", "severity", "title", "description", "location", "occurred_at", ...LINK_KEYS, "area", "involved_note"],
    record.error ? incidentErrorMessage(record.error) : "");
  return <Modal open title={t`Record an incident`} onClose={onClose}>
    <form className="grid gap-4" onSubmit={event => {
      event.preventDefault();
      if (!ready || record.isPending) return;
      record.mutate({ ...draftBody(draft), ...(area ? { area } : {}), ...(involved.trim() ? { involved_note: involved.trim() } : {}) },
        { onSuccess: incident => { onRecorded(incident); onClose(); } });
    }}>
      <IncidentFields draft={draft} onChange={patch => setDraft(current => ({ ...current, ...patch }))}
        errorOn={placed.on} pickers={{ machine_id: machines.options, room_id: rooms.options }} linkHint={t`A linked machine, loan, event, room or booking also decides which area manager sees the incident.`}
        extra={<div className="grid gap-4 sm:grid-cols-2">
          <Field label={t`Area`} error={placed.on("area")} hint={t`Left on automatic, the area comes from the linked record.`}>
            <select className="desk-input" value={area} onChange={event => setArea(event.target.value as IncidentArea | "")}>
              <option value="">{t`Automatic`}</option>
              {options(AREA_LABELS).map(row => <option key={row.value} value={row.value}>{row.label}</option>)}
            </select>
          </Field>
          <Field label={t`Person involved (optional)`} error={placed.on("involved_note")} hint={t`A name or short description.`}>
            <input className="desk-input" maxLength={200} value={involved} onChange={event => setInvolved(event.target.value)} />
          </Field>
        </div>} />
      <ErrorBlock error={machines.error} resource={t`machines`} onRetry={machines.retry} />
      <ErrorBlock error={rooms.error} resource={t`rooms`} onRetry={rooms.retry} />
      {placed.general ? <p role="alert" className="text-sm text-danger">{placed.general}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!ready || record.isPending}>
          {record.isPending ? <><BoxArt size={16} mono />{t`Recording…`}</> : t`Record incident`}</button>
      </div>
    </form>
  </Modal>;
}
