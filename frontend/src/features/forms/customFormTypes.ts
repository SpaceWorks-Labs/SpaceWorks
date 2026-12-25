import { t } from "@lingui/core/macro";
import type { FormSchemaV2, QuestionType } from "./types";
import { visibleQuestions } from "./conditions";
import { printableAllowed } from "./sections";

export const CUSTOM_QUESTION_TYPES = [
  "short_text",
  "paragraph",
  "number",
  "date",
  "single_choice",
  "multi_choice",
  "dropdown",
  "yes_no",
] as const;

export type CustomQuestionType = (typeof CUSTOM_QUESTION_TYPES)[number];

export type CustomFormQuestion = {
  id: string;
  label: string;
  type: CustomQuestionType;
  options: string[];
  required: boolean;
};

export type CustomFormSchema = CustomFormQuestion[] | null;
export type VersionedCustomFormSchema = CustomFormSchema | FormSchemaV2;

export function isVersionedForm(schema: VersionedCustomFormSchema): schema is FormSchemaV2 {
  return schema !== null && !Array.isArray(schema);
}
/** The question list of either form version: the one way to read a form's ids and labels (api-contract F3). */
export function formQuestions(schema: VersionedCustomFormSchema | undefined): readonly { id: string; label: string }[] {
  return schema ? isVersionedForm(schema) ? schema.questions : schema : [];
}
export function hasQuestions(schema: VersionedCustomFormSchema | undefined): boolean {
  return formQuestions(schema).length > 0;
}
/** The questions a printed badge may show; the server applies the same rule (`forms_schema/questions.py`). */
export function badgeQuestions(schema: VersionedCustomFormSchema | undefined): readonly { id: string; label: string }[] {
  if (!schema || !isVersionedForm(schema)) return formQuestions(schema);
  return schema.questions.filter(question => question.printable && printableAllowed(question) && question.visibility !== "server");
}
export type CustomAnswerValue = string | number | boolean | string[];
export type CustomAnswers = Partial<Record<string, CustomAnswerValue>>;

export type StoredCustomAnswer = {
  id: string;
  label: string;
  type: CustomQuestionType;
  value: CustomAnswerValue;
};

export type CustomAnswerSnapshot = {
  version: 1;
  answers: StoredCustomAnswer[];
};
export type CustomAnswerSnapshotV2 = {
  version: 2; form_id: string; form_revision: number;
  answers: { id: string; label: string; type: QuestionType; value?: unknown; derivation_id?: number; sensitive?: boolean; display_labels?: string[]; withheld?: boolean }[];
};
/** A list names a private answer without its words (decision 2329). */
export const isWithheld = (answer: object) => "withheld" in answer && answer.withheld === true;

export const CHOICE_QUESTION_TYPES = new Set<CustomQuestionType>([
  "single_choice",
  "multi_choice",
  "dropdown",
]);

/** Read when shown, so the words follow a change of language. */
export const QUESTION_TYPE_LABELS: Record<CustomQuestionType, string> = {
  get short_text() { return t`Short text`; },
  get paragraph() { return t`Paragraph`; },
  get number() { return t`Number`; },
  get date() { return t`Date`; },
  get single_choice() { return t`Single choice`; },
  get multi_choice() { return t`Multiple choice`; },
  get dropdown() { return t`Dropdown`; },
  get yes_no() { return t`Yes / No`; },
};

export function customAnswerErrors(value: unknown): Record<string, string> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(
    Object.entries(value).flatMap(([key, detail]) => {
      if (detail && typeof detail === "object" && !Array.isArray(detail)) {
        const nested = customAnswerErrors(detail);
        const text = Object.entries(nested).map(([field, message]) => `${field}: ${message}`).join(" ");
        return text ? [[key, text]] : [];
      }
      const messages = Array.isArray(detail) ? detail : [detail];
      const text = messages.filter((item): item is string => typeof item === "string").join(" ");
      return text ? [[key, text]] : [];
    }),
  );
}

export function validateCustomAnswers(schema: VersionedCustomFormSchema, answers: Record<string, unknown>) {
  const errors: Record<string, string> = {};
  if (schema && !Array.isArray(schema)) {
    for (const q of visibleQuestions(schema, answers)) {
      // Derived answers are validated by F/P's typed service, never as numeric browser values.
      if (q.type === "age_at_event") continue;
      const value = answers[q.id];
      const empty = value === undefined || value === null || value === "" || Array.isArray(value) && value.length === 0;
      if (q.required && empty) errors[q.id] = t`This question is required.`;
      if (q.type === "number" && !empty && !Number.isFinite(Number(value))) errors[q.id] = t`Enter a valid number.`;
    }
    return errors;
  }
  for (const question of schema ?? []) {
    const value = answers[question.id];
    const empty = value === undefined || value === "" || (Array.isArray(value) && value.length === 0);
    if (question.required && empty) {
      errors[question.id] = t`This question is required.`;
    } else if (question.type === "number" && !empty && !Number.isFinite(Number(value))) {
      errors[question.id] = t`Enter a valid number.`;
    }
  }
  return errors;
}
