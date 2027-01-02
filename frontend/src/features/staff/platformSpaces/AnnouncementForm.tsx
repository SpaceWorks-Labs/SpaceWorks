import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState, type FormEvent } from "react";
import { ConfirmDialog, Field } from "../../../components/ui";
import { placeFieldErrors } from "../../../lib/api/errors";
import { DateBox } from "../../../components/ui/DateBox";
import { instantOrText, unreadableDate } from "../../../lib/format";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "./ActionDialog";
import { severityLabels, useCreateAnnouncement, type AnnouncementBody, type AnnouncementSeverity } from "./announcementsApi";
import { SpacePicker, type PickedSpaces } from "./SpacePicker";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const EMPTY = { title: "", body: "", severity: "info" as AnnouncementSeverity, audience: "all_spaces" as AnnouncementBody["audience"],
  starts: "", ends: "", email: false, members: false };

function iso(local: string) {
  return local ? instantOrText(local) : null;
}

/** Compose an announcement; with no start time it goes live now. */
export function AnnouncementForm() {
  const create = useCreateAnnouncement();
  const publishing = useRef(false);
  const [form, setForm] = useState(EMPTY);
  const [spaces, setSpaces] = useState<PickedSpaces>({});
  useUnsavedWork(JSON.stringify(form) !== JSON.stringify(EMPTY) || Object.keys(spaces).length > 0);
  const set = <K extends keyof typeof EMPTY>(key: K, value: (typeof EMPTY)[K]) => setForm(current => ({ ...current, [key]: value }));
  const selectedIds = Object.keys(spaces).map(Number);
  const endsBeforeStart = Boolean(form.ends && !unreadableDate(form.ends) && !unreadableDate(form.starts) && iso(form.ends)! <= (iso(form.starts) ?? new Date().toISOString()));
  const valid = form.title.trim() && form.body.trim() && (form.audience === "all_spaces" || selectedIds.length > 0) && !endsBeforeStart
    && !unreadableDate(form.starts) && !unreadableDate(form.ends);
  // UX-D (decision 1100): an email to staff cannot be recalled, so publishing with it asks first; 400s sit on their fields.
  const [confirmEmail, setConfirmEmail] = useState(false);
  const errors = placeFieldErrors(create.error, ["title", "body", "starts_at", "ends_at", "makerspace_ids"], actionErrorText(create.error));
  const emailedNow = form.audience === "all_spaces" ? t`The announcement is emailed now to the staff of every space.`
    : plural(ph({ count: selectedIds.length }), { one: "The announcement is emailed now to the staff of # selected space.",
      other: "The announcement is emailed now to the staff of # selected spaces." });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!valid || create.isPending) return;
    if (form.email) setConfirmEmail(true); else publish();
  };
  const publish = () => {
    if (!valid || publishing.current) return;
    publishing.current = true;
    create.mutate({ title: form.title.trim(), body: form.body.trim(), severity: form.severity, audience: form.audience,
      makerspace_ids: form.audience === "selected_spaces" ? selectedIds : [], starts_at: iso(form.starts),
      ends_at: form.ends ? iso(form.ends) : null, send_email: form.email, show_to_members: form.members },
    { onSuccess: () => { setConfirmEmail(false); toast(t`Announcement created.`); setForm(EMPTY); setSpaces({}); },
      onSettled: () => { publishing.current = false; } });
  };
  return <form className="grid gap-4" aria-label={t`New announcement`} onSubmit={submit}>
    <Field label={t`Title`} error={errors.on("title")}><input className="desk-input" value={form.title} maxLength={120} onChange={event => set("title", event.target.value)} /></Field>
    <Field label={t`Message`} hint={t`${ph({ count: form.body.length })}/4000 characters.`} error={errors.on("body")}>
      <textarea className="desk-input min-h-28" value={form.body} maxLength={4000} onChange={event => set("body", event.target.value)} />
    </Field>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Kind`}>
        <select className="desk-input" value={form.severity} onChange={event => set("severity", event.target.value as AnnouncementSeverity)}>
          {(Object.entries(severityLabels()) as [AnnouncementSeverity, string][]).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </Field>
      <Field label={t`Audience`}>
        <select className="desk-input" value={form.audience} onChange={event => set("audience", event.target.value as AnnouncementBody["audience"])}>
          <option value="all_spaces">{t`Every space`}</option>
          <option value="selected_spaces">{t`Selected spaces`}</option>
        </select>
      </Field>
      <Field label={t`Starts`} hint={t`Leave empty to start now.`} error={errors.on("starts_at")}><DateBox className="desk-input" type="datetime-local" value={form.starts} onChange={event => set("starts", event.target.value)} /></Field>
      <Field label={t`Ends (optional)`} error={endsBeforeStart ? t`The end must be after the start.` : errors.on("ends_at")}>
        <DateBox className="desk-input" type="datetime-local" value={form.ends} onChange={event => set("ends", event.target.value)} />
      </Field>
    </div>
    {form.audience === "selected_spaces" ? <SpacePicker value={spaces} onChange={setSpaces} /> : null}
    {errors.on("makerspace_ids") ? <p role="alert" className="text-sm text-danger">{errors.on("makerspace_ids")}</p> : null}
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={form.email} onChange={event => set("email", event.target.checked)} />{t`Also email the staff of these spaces`}</label>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={form.members} onChange={event => set("members", event.target.checked)} />{t`Show it to members too`}</label>
    {errors.general && !confirmEmail ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!valid || create.isPending}>
      {create.isPending ? <><BoxArt size={16} mono />{t`Publishing…`}</> : t`Publish announcement`}
    </button>
    <ConfirmDialog open={confirmEmail} title={t`Publish and email the staff?`} confirmLabel={t`Publish and send email`}
      message={[emailedNow, t`An email cannot be recalled: cancelling the announcement later removes the banner but not the email.`].join(" ")}
      pending={create.isPending} error={create.error} onConfirm={publish} onCancel={() => setConfirmEmail(false)} />
  </form>;
}
