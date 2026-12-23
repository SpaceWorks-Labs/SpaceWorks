import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Field, Modal } from "../../../components/ui";
import type { TimelineKind } from "../publicProfileApi";
import { timelineCopy } from "../timelineCopy";
import type { TimelineDraft, TimelineEntry } from "./profileEditApi";
import { placeFieldErrors } from "../../../lib/api/errors";
import { BoxArt } from "../../../components/BoxSpinner";

const placeholders = (): Record<TimelineKind, { title: string; organization: string }> => ({
  experience: { title: t`Role, e.g. Hardware intern`, organization: t`Company or team` },
  education: { title: t`Qualification, e.g. B.Tech, Electronics`, organization: t`School or university` },
  volunteering: { title: t`Role, e.g. Workshop mentor`, organization: t`Organisation or community` },
});

export function blankDraft(kind: TimelineKind): TimelineDraft {
  return { kind, title: "", organization: "", location: "", start: "", end: null, description: "", order: 0 };
}

/** One add/edit dialog for every timeline kind. Dates are calendar dates; an empty end means ongoing. */
export function TimelineEntryForm({ entry, kind, pending, error, onCancel, onSave }: {
  entry?: TimelineEntry; kind: TimelineKind; pending: boolean; error: unknown;
  onCancel: () => void; onSave: (draft: TimelineDraft) => void;
}) {
  const [draft, setDraft] = useState<TimelineDraft>(() => entry ? { ...entry } : blankDraft(kind));
  const set = (changes: Partial<TimelineDraft>) => setDraft(current => ({ ...current, ...changes }));
  const backwards = Boolean(draft.end && draft.start && draft.end < draft.start);
  const ready = draft.title.trim() !== "" && draft.start !== "" && !backwards;
  const copy = timelineCopy()[kind];
  const placeholder = placeholders()[kind];
  const errors = placeFieldErrors(error, ["title", "organization", "location", "start", "end", "description"]);
  const submit = () => { if (ready && !pending) onSave({ ...draft, title: draft.title.trim(), end: draft.end || null }); };
  return <Modal open onClose={onCancel} busy={pending} title={entry ? copy.edit : copy.add} footer={
    <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button type="button" className="desk-button w-full sm:w-auto" disabled={pending} onClick={onCancel}>{t`Cancel`}</button>
      <button type="submit" form="timeline-entry-form" className="desk-button-primary w-full sm:w-auto" disabled={!ready || pending}>{pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}</button>
    </div>}>
    <form id="timeline-entry-form" className="grid gap-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <Field label={t`Title`} error={errors.on("title")}>
        <input className="desk-input font-normal" required maxLength={200} placeholder={placeholder.title}
          value={draft.title} onChange={event => set({ title: event.target.value })} />
      </Field>
      <Field label={t`Organisation`} error={errors.on("organization")}>
        <input className="desk-input font-normal" maxLength={200} placeholder={placeholder.organization}
          value={draft.organization} onChange={event => set({ organization: event.target.value })} />
      </Field>
      <Field label={t`Location`} error={errors.on("location")}>
        <input className="desk-input font-normal" maxLength={200} value={draft.location}
          onChange={event => set({ location: event.target.value })} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t`Start date`} error={errors.on("start")}>
          <input type="date" className="desk-input font-normal" required value={draft.start}
            onChange={event => set({ start: event.target.value })} />
        </Field>
        <Field label={t`End date`} hint={t`Leave empty if it's ongoing.`} error={backwards ? t`End must be on or after the start.` : errors.on("end")}>
          <input type="date" className="desk-input font-normal" value={draft.end ?? ""} min={draft.start || undefined}
            onChange={event => set({ end: event.target.value || null })} />
        </Field>
      </div>
      <Field label={t`Description`} error={errors.on("description")}>
        <textarea className="desk-input font-normal" rows={3} maxLength={4000} value={draft.description}
          onChange={event => set({ description: event.target.value })} />
      </Field>
      {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    </form>
  </Modal>;
}
