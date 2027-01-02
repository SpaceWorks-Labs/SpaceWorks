import { ph, t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { visibleQuestions } from "./conditions";
import { QuestionInput } from "./QuestionInput";
import { ageAtEvent } from "./ageAtEvent";
import { FileInput, type UploadFormFiles } from "./FileInput";
import { FILE_PURPOSES, type FileReference, type FormContext } from "./types";
import { formItems } from "./sections";
import { FormSectionHeading } from "./FormSectionHeading";
import { SENSITIVE_KEYS, type FieldErrors, type FormSchemaV2, type FormState, type Question } from "./types";

function sharedWithText(disclosure: Question["disclosure"]) {
  const audiences = [disclosure?.organizer !== false && t`organizers`, disclosure?.reviewer && t`reviewers`, disclosure?.judge && t`judges`]
    .filter(Boolean).join(", ");
  return audiences ? t`Shared with: ${audiences}.` : t`Shared with: event processing only.`;
}

function errorText(error: FieldErrors[string] | undefined): string {
  if (!error) return "";
  if (typeof error === "string") return error;
  if (Array.isArray(error)) return error.join(" ");
  return Object.entries(error).map(([key, message]) => `${key}: ${Array.isArray(message) ? message.join(" ") : message}`).join(" ");
}
export function FormV2Fields({ schema, value, onChange, errors = {}, renderAsset, context, uploadFiles, openFile, allowSavedDetails = true, showDisclosure = true, stored = [] }: {
  /** Questions whose answer is stored but not shown here; one stays as it is until a new answer is given. */
  stored?: readonly string[];
  /** False for tests: answers there are graded, not shared with organizers, so the sharing note is not shown. */
  showDisclosure?: boolean;
  allowSavedDetails?: boolean;
  schema: FormSchemaV2; value: FormState; onChange: (state: FormState) => void; errors?: FieldErrors;
  renderAsset?: (question: Question, selected: unknown, onChange: (value: unknown) => void) => ReactNode;
  context?: FormContext; uploadFiles?: UploadFormFiles;
  /** Decision 989: lets a person open a file they attached (an application's file questions). */
  openFile?: (reference: FileReference) => Promise<void>;
}) {
  return <div className="grid gap-6">{formItems(schema, visibleQuestions(schema, value.answers)).map(item => {
    if (item.kind === "section") return <FormSectionHeading key={item.section.id} section={item.section} />;
    const q = item.question;
    const saveKey = allowSavedDetails ? q.type === "age_at_event" ? "date_of_birth" : q.profile_field_key : undefined;
    const defaultSave = Boolean(saveKey && !SENSITIVE_KEYS.has(saveKey) && !schema.questions.some(item => item.profile_field_key === saveKey && item.sensitive));
    const source = value.derivations[q.id]?.source;
    const error = errorText(errors[q.id]);
    const changeAnswer = (answer: unknown) => {
      const choices = { ...value.save_choices };
      const versions = { ...value.saved_detail_versions };
      if (saveKey && choices[saveKey] === undefined) { choices[saveKey] = defaultSave; versions[saveKey] ??= 0; }
      onChange({ ...value, answers: { ...value.answers, [q.id]: answer }, save_choices: choices, saved_detail_versions: versions });
    };
    const descriptionId = `question-${q.id}-description`;
    return <fieldset key={q.id} className="grid min-w-0 gap-2 rounded-2xl border border-line bg-panel p-4">
      <legend className="px-1 text-sm font-semibold text-ink">{q.label}{q.required ? ` ${t`(required)`}` : ""}{q.quiz?.points ? ` · ${t`Points: ${ph({ points: q.quiz.points })}`}` : ""}</legend>
      <div id={descriptionId} className="grid gap-1 text-sm text-muted">{q.help ? <p>{q.help}</p> : null}
        {!showDisclosure ? null : q.sensitive && context === "application" && q.type === "file" ? <p>{t`Only you and the team that reviews your application can open this file.`}</p> : q.sensitive ? <p>{t`Only you and finance can see this answer.`}</p> : <p>{sharedWithText(q.disclosure)}</p>}
        {stored.includes(q.id) ? <p>{t`An answer is stored. It stays unless you enter a new one.`}</p> : null}</div>
      {q.type === "age_at_event" ? <div className="grid gap-2">
        <p className="text-sm text-muted">{t`Age is calculated at the event start${ph({ eventContext: schema.event_context ? ` (${schema.event_context.as_of_date})` : "" })}. Your birth date is private unless this form separately asks for it.`}</p>
        {source?.kind === "saved_detail" ? <p className="text-sm">{t`Using your saved birth date.`}</p> : <label className="grid gap-1 text-sm">{t`Date of birth`}<input className="desk-input" type="date" required={q.required} value={source?.kind === "inline_dob" ? source.date_of_birth : ""} onChange={e => {
          if (!schema.event_context) return;
          onChange({ ...value, derivations: { ...value.derivations, [q.id]: { source: { kind: "inline_dob", date_of_birth: e.target.value }, reviewed_event_date_revision: -1, reviewed_as_of_date: "" } }, save_choices: { ...value.save_choices, date_of_birth: value.save_choices.date_of_birth ?? false }, saved_detail_versions: { ...value.saved_detail_versions, date_of_birth: value.saved_detail_versions.date_of_birth ?? 0 } });
        }} /></label>}
        {source?.kind === "inline_dob" && schema.event_context ? <p className="text-sm">{t`Age at event start: `}{ageAtEvent(source.date_of_birth, schema.event_context.as_of_date) ?? t`Enter a valid date`}</p> : null}
        {value.derivations[q.id] && schema.event_context ? <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" required={q.required} checked={value.derivations[q.id].reviewed_event_date_revision === schema.event_context.event_date_revision && value.derivations[q.id].reviewed_as_of_date === schema.event_context.as_of_date} onChange={e => onChange({ ...value, derivations: { ...value.derivations, [q.id]: { ...value.derivations[q.id], reviewed_event_date_revision: e.target.checked ? schema.event_context!.event_date_revision : -1, reviewed_as_of_date: e.target.checked ? schema.event_context!.as_of_date : "" } } })} />{t`I reviewed the event start date used for my age`}</label> : null}
      </div> : q.type === "file" ? <FileInput key={`${schema.form_id}:${schema.revision}:${q.id}`} question={q} value={value.answers[q.id]} onChange={changeAnswer} upload={context && q.file?.purpose === FILE_PURPOSES[context] ? uploadFiles : undefined} openFile={openFile} invalid={Boolean(error)} describedBy={`${descriptionId}${error ? ` question-${q.id}-error` : ""}`} /> : q.type === "asset_reference" && renderAsset ? renderAsset(q, value.answers[q.id], changeAnswer) : <QuestionInput question={q} value={value.answers[q.id]} onChange={changeAnswer} invalid={Boolean(error)} describedBy={`${descriptionId}${error ? ` question-${q.id}-error` : ""}`} />}
      {error ? <p id={`question-${q.id}-error`} role="alert" className="text-sm text-danger">{error}</p> : null}
      {saveKey ? <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={value.save_choices[saveKey] ?? defaultSave} onChange={e => onChange({ ...value, save_choices: { ...value.save_choices, [saveKey]: e.target.checked }, saved_detail_versions: { ...value.saved_detail_versions, [saveKey]: value.saved_detail_versions[saveKey] ?? 0 } })} />{t`Save `}{q.type === "age_at_event" ? t`date of birth` : q.label.toLowerCase()} {t` to my Saved details`}</label> : null}
    </fieldset>;
  })}</div>;
}
