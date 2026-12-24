import { t } from "@lingui/core/macro";
import type { VersionedCustomFormSchema } from "../forms/customFormTypes";
import type { StoredAnswers } from "../forms/useEventForm";

/** What an answers form is filled with, for the member and for staff (`registration_answers_read.py`). */
export type EditableAnswers = StoredAnswers & { form: VersionedCustomFormSchema; can_edit: boolean };

const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);

/** Read the answer of the server field by field, so a field it stops sending fails here instead of emptying the form. */
export function readEditableAnswers(answer: unknown): EditableAnswers {
  if (isObject(answer) && isObject(answer.answers) && Array.isArray(answer.stored) && typeof answer.can_edit === "boolean"
    && (answer.form === null || Array.isArray(answer.form) || isObject(answer.form) && Array.isArray(answer.form.questions))) {
    return { form: answer.form as VersionedCustomFormSchema, answers: answer.answers, stored: answer.stored.map(String), can_edit: answer.can_edit };
  }
  throw new Error(t`The answers could not be read.`);
}
