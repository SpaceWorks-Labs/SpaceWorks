import { t } from "@lingui/core/macro";
import { useRef, useState, type ReactNode } from "react";

import { StructuredApiError } from "../../lib/api/errors";
import { memberFormInput, visibleQuestions } from "./conditions";
import { CustomFormFields } from "./CustomFormFields";
import { customAnswerErrors, isVersionedForm, validateCustomAnswers, type CustomAnswers, type VersionedCustomFormSchema } from "./customFormTypes";
import { FormV2Fields } from "./FormV2Fields";
import type { FormSchemaV2, FormState } from "./types";

const EMPTY: FormState = { answers: {}, derivations: {}, save_choices: {}, saved_detail_versions: {} };
/** The answers an edit starts from. `stored`: questions with a private answer that is not sent to this person. */
export type StoredAnswers = { answers: Record<string, unknown>; stored: readonly string[] };

const same = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);
const blank = (value: unknown): boolean => value === undefined || value === null || value === ""
  || typeof value === "object" && Object.values(value).every(blank);
/** The answers this person changed, against the ones the form was filled with. */
function changedAnswers(before: Record<string, unknown>, now: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(now).filter(([id, value]) => !same(value, before[id]) && !(blank(value) && blank(before[id]))));
}

/** A required age answer: the member gives a birth date and confirms the event date it was worked out for. */
function ageErrors(schema: FormSchemaV2, form: FormState) {
  return Object.fromEntries(visibleQuestions(schema, form.answers).flatMap(question => {
    if (question.type !== "age_at_event") return [];
    const given = form.derivations[question.id];
    const birthDate = given?.source.kind === "inline_dob" ? given.source.date_of_birth : given ? "saved" : "";
    if (!birthDate) return question.required ? [[question.id, t`Enter your date of birth.`]] : [];
    return given.reviewed_event_date_revision < 1
      ? [[question.id, t`Confirm that you reviewed the event date used for your age.`]] : [];
  }));
}

/**
 * The questions of an event form in either version, and the part of the request that answers them (api-contract F1-F3).
 * `onBehalf`: staff answer for someone else. They may not save details to that person's account or give their birth
 * date, so an age question is left out, and `memberOnly` says that a required one stops them.
 * `edit`: correct stored answers (api-contract-r2 F3). `changes` then holds only what this person changed.
 */
export function useEventForm(schema: VersionedCustomFormSchema | undefined, { error, onBehalf = false, edit }: { error?: unknown; onBehalf?: boolean; edit?: StoredAnswers } = {}) {
  const [form, setForm] = useState<FormState>(() => ({ ...EMPTY, answers: { ...edit?.answers } }));
  const [base, setBase] = useState(edit);
  if (edit && edit !== base) {
    // The stored answers were loaded again: take them, and keep what was typed since.
    setBase(edit);
    setForm(current => ({ ...current, answers: { ...edit.answers, ...changedAnswers(base?.answers ?? {}, current.answers) } }));
  }
  const stored = edit?.stored ?? [];
  const [problems, setProblems] = useState<Record<string, string>>({});
  const attempt = useRef({ sent: "", id: "" });
  const versioned = schema && isVersionedForm(schema) ? schema : null;
  const shown = versioned && onBehalf
    ? { ...versioned, questions: versioned.questions.filter(question => question.type !== "age_at_event") } : versioned;
  const memberOnly = Boolean(versioned && onBehalf
    && visibleQuestions(versioned, form.answers).some(question => question.type === "age_at_event" && question.required && !stored.includes(question.id)));
  const refusal = error instanceof StructuredApiError ? error.body : null;
  const errors = { ...customAnswerErrors(refusal?.custom_answers ?? (versioned ? refusal?.fields : undefined)), ...problems };

  const reset = () => { setForm(EMPTY); setProblems({}); attempt.current = { sent: "", id: "" }; };
  /** Shows what is missing beside its question; true when nothing is. */
  const check = () => {
    const all = { ...validateCustomAnswers(shown ?? schema ?? null, form.answers), ...(shown ? ageErrors(shown, form) : {}) };
    // A stored answer that was not touched is there, although this person cannot see it.
    const found = Object.fromEntries(Object.entries(all).filter(([id]) =>
      !(stored.includes(id) && blank(form.answers[id]) && !form.derivations[id])));
    setProblems(found);
    return !Object.keys(found).length;
  };
  /** The answers in the shape the form's version needs. */
  const answers = (): Record<string, unknown> => {
    if (!shown) return { custom_answers: form.answers };
    const mapped = shown.questions.flatMap(question => question.profile_field_key ? [question.profile_field_key] : []);
    return memberFormInput(shown, onBehalf ? { ...form, save_choices: Object.fromEntries(mapped.map(key => [key, false])) } : form);
  };
  /** One id per attempt: a retry of the same request keeps it, a changed request gets a new one. */
  const operationId = (request: unknown) => {
    const sent = JSON.stringify(request);
    if (attempt.current.sent !== sent) attempt.current = { sent, id: crypto.randomUUID() };
    return attempt.current.id;
  };
  /** The whole request body: `rest` with the answers and, for a version 2 form, its operation id. */
  const body = (rest: Record<string, unknown>): Record<string, unknown> => {
    const request = { ...answers(), ...rest };
    return shown ? { ...request, operation_id: operationId(request) } : request;
  };

  /** The request of an edit: a version 2 form sends what changed (null clears an answer), a version 1 form all of it. */
  const changes = (): Record<string, unknown> | null => {
    const changed = changedAnswers(edit?.answers ?? {}, form.answers);
    if (!shown) return Object.keys(changed).length ? { custom_answers: form.answers } : null;
    const input = memberFormInput(shown, form);
    const visible = new Set(visibleQuestions(shown, form.answers).map(question => question.id));
    const sent = Object.fromEntries(Object.entries(changed).filter(([id]) => visible.has(id))
      .map(([id, value]) => [id, blank(value) ? null : (input.answers as Record<string, unknown>)[id]]));
    const ages = Object.keys(input.derivations).length > 0;
    if (!ages && !Object.keys(sent).length) return null;
    const request = { form: input.form, answers: sent, ...(ages ? { derivations: input.derivations } : {}),
      event_date_revision: input.event_date_revision };
    return { ...request, operation_id: operationId(request) };
  };

  const dirty = Object.keys(changedAnswers(edit?.answers ?? {}, form.answers)).length > 0 || Object.keys(form.derivations).length > 0;

  const fields = (disabled = false): ReactNode => {
    if (!schema) return null;
    if (!shown) return isVersionedForm(schema) ? null : <CustomFormFields schema={schema} answers={form.answers as CustomAnswers}
      onChange={answers => setForm(current => ({ ...current, answers }))} errors={errors} disabled={disabled} />;
    return <fieldset disabled={disabled} className="grid min-w-0 gap-4">
      <FormV2Fields schema={shown} value={form} onChange={setForm} errors={errors} allowSavedDetails={!onBehalf && !edit}
        stored={stored.filter(id => blank(form.answers[id]) && !form.derivations[id])} />
      {memberOnly ? <p role="alert" className="text-sm text-danger">
        {edit ? t`This form asks for the member's age, which only they can give. Ask them to change the answers on their own ticket page.`
          : t`This form asks for the member's age, which only they can give. Ask them to register from their own account.`}</p> : null}
    </fieldset>;
  };
  return { fields, check, answers, changes, body, operationId, reset, memberOnly, dirty, versioned: Boolean(versioned) };
}
