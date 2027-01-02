// Programme settings: name, description, number prefix, validity, approval, joining, photo
// mode, the public check page, and the join-form questions (placement front/back/hidden).
import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorText, Field } from "../../../components/ui";
import { placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { useUpdateProgramme, type Programme, type Question } from "./api";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { NumberInput } from "../../../components/ui/NumberInput";
import { keepTyped } from "../../../lib/keepTyped";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** The programme as it is now, from a 409 `stale_version` (someone saved first), else null. */
function staleCurrent(error: unknown): Programme | null {
  if (!(error instanceof StructuredApiError) || error.status !== 409 || error.code !== "stale_version") return null;
  const current = error.body.current;
  return current && typeof current === "object" && "form_schema" in current ? current as Programme : null;
}

// Saved details that may fill a join answer (backend id_programmes/prefill.py PREFILL_KEYS):
// never date of birth, emergency contact, dietary or access needs, the resume or skills.
const savedDetails = () => [["", t`Nothing (typed by hand)`], ["name", t`Name`], ["phone", t`Phone`],
  ["institution", t`Institution`], ["organization", t`Organisation`], ["study_level", t`Study level`], ["country", t`Country`],
  ["shirt_size", t`T-shirt size`], ["github_url", t`GitHub link`], ["linkedin_url", t`LinkedIn link`], ["portfolio_url", t`Portfolio link`]];

/** The questions with the option lines typed into them. */
const withOptions = (questions: Question[], typed: Record<string, string>) => questions.map(question => question.type === "choice"
  && typed[question.key] !== undefined ? { ...question, options: typed[question.key].split("\n").map(item => item.trim()).filter(Boolean) } : question);

export function ProgrammeSettings({ programme }: { programme: Programme }) {
  return <ProgrammeSettingsForm key={`${programme.makerspace}/${programme.id}/${programme.archived_at ?? ""}`} programme={programme} />;
}

function ProgrammeSettingsForm({ programme }: { programme: Programme }) {
  const update = useUpdateProgramme(programme.id);
  const [baseline, setBaseline] = useState(programme);
  const [draft, setDraft] = useState<Programme>(programme);
  const [optionDrafts, setOptionDrafts] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const set =<K extends keyof Programme>(key: K, value: Programme[K]) => setDraft((current) => ({ ...current, [key]: value }));
  const setQuestion = (index: number, patch: Partial<Question>) =>
    set("form_schema", draft.form_schema.map((question, i) => (i === index ? { ...question, ...patch } : question)));
  useUnsavedWork(Object.entries({ ...draft, form_schema: withOptions(draft.form_schema, optionDrafts) })
    .some(([key, value]) => JSON.stringify(value) !== JSON.stringify(baseline[key as keyof Programme])));
  const input = "desk-input min-h-11";
  const label = "grid gap-1 text-xs font-semibold text-muted";
  const usesDays = draft.validity_mode === "days";
  const days = draft.validity_days ?? 365;
  const validDays = !usesDays || (Number.isInteger(days) && days >= 1 && days <= 3650);
  const errors = placeFieldErrors(update.error, usesDays ? ["validity_days"] : []);

  return <form className="grid max-w-2xl gap-4" onSubmit={(event) => {
    event.preventDefault();
    if (!validDays || update.isPending) return;
    const { counts: _c, can_manage: _m, id: _i, organization: _o, organization_slug: _s, makerspace: _k, slug: _g,
      next_sequence: _n, created_at: _a, updated_at: _u, version: _v, ...patch } = draft;
    const candidate = { ...patch, ...(usesDays ? { validity_days: days } : {}), form_schema: withOptions(patch.form_schema, optionDrafts) };
    const changes = Object.fromEntries(Object.entries(candidate).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(baseline[key as keyof Programme])));
    if (!Object.keys(changes).length) return;
    setConflict(false);
    update.mutate({ ...changes, ...(baseline.version ? { version: baseline.version } : {}) }, {
      onSuccess: saved => {
        const sent = { ...draft, form_schema: withOptions(draft.form_schema, optionDrafts) };
        setBaseline(saved); setOptionDrafts(now => keepTyped(now, optionDrafts, {}));
        setDraft(now => keepTyped({ ...now, form_schema: withOptions(now.form_schema, optionDrafts) }, sent, saved));
      },
      onError: error => {
        const current = staleCurrent(error);
        if (!current) return;
        // Rebase: the latest record with only this person's changes on top, so nothing they typed is lost and
        // the next save carries the fresh version.
        setBaseline(current); setDraft({ ...current, ...changes } as Programme); setConflict(true);
      },
    });
  }}>
    <label className={label}><span>{t`Name`}</span><input className={input} value={draft.name} maxLength={80} onChange={(e) => set("name", e.target.value)} /></label>
    <label className={label}><span>{t`Description (shown on the join page)`}</span>
      <textarea className="desk-input min-h-20" value={draft.description} onChange={(e) => set("description", e.target.value)} /></label>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className={label}><span>{t`Status`}</span><select className={input} value={draft.status} onChange={(e) => set("status", e.target.value as Programme["status"])}>
        <option value="draft">{t`Draft`}</option><option value="active">{t`Open`}</option><option value="closed">{t`Closed`}</option></select></label>
      <label className={label}><span>{t`Number prefix (2-6 letters)`}</span>
        <input className={`${input} uppercase`} value={draft.id_prefix} maxLength={6} onChange={(e) => set("id_prefix", e.target.value.toUpperCase())} /></label>
      <label className={label}><span>{t`Cards are valid`}</span>
        <select className={input} value={draft.validity_mode} onChange={(e) => set("validity_mode", e.target.value as Programme["validity_mode"])}>
          <option value="none">{t`With no end date`}</option><option value="fixed_date">{t`Until a date`}</option><option value="days">{t`For a number of days`}</option></select></label>
      {draft.validity_mode === "fixed_date" ? <label className={label}><span>{t`Until`}</span>
        <input className={input} type="date" value={draft.valid_until ?? ""} onChange={(e) => set("valid_until", e.target.value || null)} /></label> : null}
      {usesDays ? <Field label={t`Days from approval`} error={validDays ? errors.on("validity_days") : t`Enter a whole number of days from 1 to 3,650.`}>
        <NumberInput className={input} min={1} max={3650} value={days} onChange={next => set("validity_days", next)} /></Field> : null}
      <label className={label}><span>{t`Photo`}</span><select className={input} value={draft.photo_mode} onChange={(e) => set("photo_mode", e.target.value as Programme["photo_mode"])}>
        <option value="none">{t`No photo`}</option><option value="optional">{t`Optional`}</option><option value="required">{t`Required`}</option></select></label>
    </div>
    {([["registration_open", t`Joining is open (needs the Open status)`], ["requires_approval", t`New people need approval`],
      ["public_verify", t`Public check page for these cards`]] as const).map(([key, text]) => <label key={key} className="flex min-h-11 items-center gap-2 text-sm text-ink">
      <input type="checkbox" className="h-5 w-5" checked={draft[key]} onChange={(e) => set(key, e.target.checked)} />{text}</label>)}
    <fieldset className="grid gap-3"><legend className="mb-1 text-sm font-semibold text-ink">{t`Join-form questions`}</legend>
      {draft.form_schema.map((question, index) => <div key={index} className="grid gap-2 rounded-control border border-line p-3 sm:grid-cols-2">
        <label className={label}><span>{t`Question`}</span><input className={input} value={question.label} maxLength={120}
          onChange={(e) => setQuestion(index, { label: e.target.value })} /></label>
        <label className={label}><span>{t`Answer type`}</span><select className={input} value={question.type} onChange={(e) => setQuestion(index, { type: e.target.value as Question["type"] })}>
          <option value="text">{t`Text`}</option><option value="choice">{t`Choice`}</option><option value="email">{t`Email`}</option><option value="phone">{t`Phone`}</option></select></label>
        {question.type === "choice" ? <label className={`${label} sm:col-span-2`}><span>{t`Options, one per line`}</span>
          <textarea className="desk-input min-h-20" value={optionDrafts[question.key] ?? (question.options ?? []).join("\n")}
            onChange={(e) => setOptionDrafts({ ...optionDrafts, [question.key]: e.target.value })} /></label> : null}
        <label className={label}><span>{t`On the card`}</span><select className={input} value={question.placement}
          onChange={(e) => setQuestion(index, { placement: e.target.value as Question["placement"] })}>
          <option value="hidden">{t`Not printed`}</option><option value="front">{t`Front`}</option><option value="back">{t`Back`}</option></select></label>
        <label className={label}><span>{t`Offer to fill from Saved details`}</span><select className={input} value={question.saved_details_key ?? ""}
          onChange={(e) => setQuestion(index, { saved_details_key: e.target.value })}>
          {savedDetails().map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></label>
        <div className="flex items-end gap-3">
          <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-5 w-5" checked={question.required}
            onChange={(e) => setQuestion(index, { required: e.target.checked })} />{t`Required`}</label>
          <button type="button" className="desk-button-ghost min-h-11" onClick={() => set("form_schema", draft.form_schema.filter((_q, i) => i !== index))}>{t`Remove`}</button>
        </div>
      </div>)}
      {draft.form_schema.length < 12 ? <div><button type="button" className="desk-button min-h-11" onClick={() => set("form_schema", [...draft.form_schema,
        { key: `q${Date.now().toString(36)}`, label: "", type: "text", required: false, placement: "hidden" }])}>{t`Add a question`}</button></div> : null}
    </fieldset>
    {conflict ? <p role="alert" className="text-sm text-danger">{t`Someone else saved these settings while you were editing. Your changes are kept on top of theirs: check them and save again.`}</p>
      : errors.general ? <ErrorText message={errors.general} /> : null}
    {update.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Saved.`}</LiveStatus> : null}
    <div><button type="submit" className="desk-button-primary min-h-11" disabled={!validDays || update.isPending}>{update.isPending ? t`Saving…` : t`Save settings`}</button></div>
  </form>;
}
