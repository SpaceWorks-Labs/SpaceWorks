export const QUESTION_TYPES = ["short_text", "long_text", "number", "date", "date_of_birth", "single_choice", "multi_choice", "yes_no", "email", "phone", "url", "asset_reference", "age_at_event", "emergency_contact", "money", "file", "itinerary", "linear_scale", "rating", "grid_single", "grid_multi", "dropdown", "time", "signature"] as const;
/** JOIN-B: the Google-Forms-class types layered on schema v2; each carries its own configuration key. */
export const EXTRA_TYPES = ["linear_scale", "rating", "grid_single", "grid_multi", "dropdown", "time", "signature"] as const;
export const PATTERN_TYPES = ["short_text", "long_text", "email", "phone", "url"] as const;
export type FormContext = "stage" | "claim" | "payee" | "application";
export type FilePurpose = "stage_form_file" | "reimbursement_receipt" | "reimbursement_payee_document" | "application_form_file";
export const FILE_PURPOSES: Record<FormContext, FilePurpose> = { stage: "stage_form_file", claim: "reimbursement_receipt", payee: "reimbursement_payee_document", application: "application_form_file" };
export type MoneyValue = { amount_minor: number; currency: string };
export type FileReference = { asset_id: number; generation: number; sha256: string; filename?: string };
export const TRAVEL_MODES = ["rail", "air", "bus", "car", "other"] as const;
export type ItineraryValue = { mode: typeof TRAVEL_MODES[number]; origin?: string | null; destination?: string | null; depart_at?: string | null; arrive_at?: string | null };
export type CompoundInputProps = { question: Question; value: unknown; onChange: (value: unknown) => void; invalid?: boolean; describedBy?: string };
export type QuestionType = typeof QUESTION_TYPES[number];
export type Condition = { all: Condition[] } | { any: Condition[] } | {
  field_id: string; op: "eq" | "ne" | "in" | "contains" | "is_set" | "gt" | "gte" | "lt" | "lte"; value?: unknown;
};
export interface Question {
  id: string; type: QuestionType; label: string; required?: boolean; help?: string; placeholder?: string;
  profile_field_key?: string; show_if?: Condition;
  visibility?: "member" | "server";
  sensitive?: boolean;
  money?: { currencies: string[]; min_minor?: number; max_minor?: number };
  file?: { purpose: FilePurpose; max_files: number; max_bytes_each: number; mime_types?: string[] };
  scale?: { min?: number; max: number; min_label?: string; max_label?: string };
  grid?: { rows: GridAxis[]; columns: GridAxis[]; require_each_row?: boolean };
  consent?: { statement: string };
  pattern?: string; pattern_message?: string;
  /** Test mode only: points and the answer key. The member API never returns `correct` or feedback. */
  quiz?: QuestionQuiz;
  itinerary?: { modes: ItineraryValue["mode"][] };
  options?: { id: string; label: string; other?: boolean }[];
  bounds?: { min?: number; max?: number; min_length?: number; max_length?: number; min_selections?: number; max_selections?: number; other_max_length?: number };
  disclosure?: { organizer: boolean; reviewer: boolean; judge: boolean };
  /** Parity O-B4: a plain, non-sensitive membership answer the member card may print. */
  printable?: boolean;
}
export type GridAxis = { id: string; label: string };
export type QuestionQuiz = { points: number; correct?: unknown; manual?: boolean; tolerance?: number; feedback_correct?: string; feedback_incorrect?: string };
export type QuizSettings = { pass_mark_percent: number; max_attempts: number | null; show_results: "none" | "score" | "full" };
export type BlockKind = "heading" | "description" | "image";
/** Parity O-B2 + JOIN-B: a block with no answer, shown above the question `before` names: heading, description text or image. */
export type FormSection = { id: string; before: string; heading: string; help?: string; kind?: BlockKind; body?: string; image_url?: string; alt?: string; page_break?: boolean };
export interface FormSchemaV2 {
  schema_version: 2; form_id: string; revision: number; questions: Question[];
  sections?: FormSection[];
  quiz?: QuizSettings;
  event_context?: { event_id: number; event_date_revision: number; timezone_name: string; as_of_date: string };
}
export type Answers = Record<string, unknown>;
export type FieldErrors = Record<string, string | string[] | Record<string, string | string[]>>;
export type Derivation = { source: { kind: "inline_dob"; date_of_birth: string } | { kind: "saved_detail"; field_key: "date_of_birth"; version: number }; reviewed_event_date_revision: number; reviewed_as_of_date: string };
export interface FormState {
  answers: Answers; derivations: Record<string, Derivation>; save_choices: Record<string, boolean>;
  saved_detail_versions: Record<string, number>;
}
export const SENSITIVE_KEYS = new Set(["resume", "date_of_birth", "dietary_needs", "accessibility_needs", "emergency_contact"]);
export const PROFILE_KEYS = ["name", "phone", "institution", "organization", "study_level", "country", "skills", "github_url", "linkedin_url", "portfolio_url", "resume", "shirt_size", "dietary_needs", "accessibility_needs", "emergency_contact", "date_of_birth", "age_at_event"] as const;
