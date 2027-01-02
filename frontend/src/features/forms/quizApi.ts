// Decision 975 (JOIN-B): tests (quizzes) on the form engine. Every key carries the space id. Row types come from the
// generated schema (`Refine` narrows its JSON fields); the result payloads and the diff stay hand-typed because the
// serializers declare them as free JSON.
import type {
  QuizAttemptDetail, QuizAttemptMember, QuizAttemptStaff, QuizAttemptStatusEnum, QuizListItem, QuizMemberListItem,
  QuizQuestionSummary, QuizResults as QuizResultsWire, QuizStaff as QuizStaffWire, QuizVersionRow,
} from "../../generated/api";
import { memberRequest, staffRequest } from "../../lib/api";
import { saveStaffDownload } from "../../lib/api/requests";
import type { Paginated } from "../../lib/usePaginatedQuery";
import type { Refine } from "../../lib/wireTypes";
import type { FormSchemaV2 } from "./types";

export type QuizStatus = QuizAttemptStatusEnum;
export type QuizSummary = QuizListItem;
export type QuizStaff = Refine<QuizStaffWire, { schema: FormSchemaV2 }>;
export type QuestionVerdict = { id: string; label?: string; max_points: number; points: number; status: "correct" | "incorrect" | "pending"; feedback?: string; correct?: unknown };
export type QuizResult = { points?: number; max_points?: number; percent?: number | null; passed: boolean | null; status: QuizStatus; pending_ids?: string[]; questions?: QuestionVerdict[] };
export type StaffAttempt = Refine<QuizAttemptStaff, { result: QuizResult }>;
export type AttemptDetail = Refine<QuizAttemptDetail, { result: QuizResult; answers: { id: string; value?: unknown }[]; schema: FormSchemaV2 }>;
/** A list row (`QuizMemberListItem`); the detail read adds the member-safe schema. */
export type MemberQuiz = QuizMemberListItem & { schema?: FormSchemaV2 };
export type MemberAttempt = Refine<QuizAttemptMember, { result: QuizResult }>;
export type QuestionSummary = QuizQuestionSummary;
export type QuizResults = QuizResultsWire;
export type VersionRow = QuizVersionRow;
export type SchemaDiff = { from_revision: number; to_revision: number; added: { id: string; label: string }[]; removed: { id: string; label: string }[]; moved: { id: string }[]; changed: { id: string; label: string; fields: Record<string, unknown> }[]; sections: unknown[]; settings: unknown[]; identical?: boolean };
export type QuizInput = { title: string; description?: string; schema: FormSchemaV2 };
// Decision 2094: every quiz list is the standard page envelope. The generated `QuizList`/`MemberQuizList`/
// `QuizAttemptList` still carry the dropped `truncated` until the OpenAPI snapshot is regenerated.
type CountedList<T> = Paginated<T>;
type AttemptFilters = { status: string; search: string };
type AttemptPage = CountedList<StaffAttempt>;
const pageQuery = (params: URLSearchParams, page: number) => {
  if (page > 1) params.set("page", String(page));
  return params.size ? `?${params}` : "";
};

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });
const base = (id: number) => `/admin/makerspaces/${id}/quizzes`;
const attemptParams = ({ status, search }: AttemptFilters) => {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (search.trim()) params.set("search", search.trim());
  return params;
};

export const quizKeys = {
  all: (space: number) => ["quizzes", space] as const,
  list: (space: number, archived: boolean, page = 1) => ["quizzes", space, "list", archived, page] as const,
  one: (space: number, id: number) => ["quizzes", space, "one", id] as const,
  versions: (space: number, id: number) => ["quizzes", space, "versions", id] as const,
  results: (space: number, id: number) => ["quizzes", space, "results", id] as const,
  attempts: (space: number, id: number, filters: AttemptFilters, page: number) => ["quizzes", space, "attempts", id, filters, page] as const,
  attempt: (space: number, id: number) => ["quizzes", space, "attempt", id] as const,
  member: (space: number, search = "", page = 1) => ["member", "quizzes", space, ...(search ? ["search", search] : []),
    ...(page > 1 ? ["page", page] : [])] as const,
  memberOne: (space: number, id: number) => ["member", "quizzes", space, id] as const,
  memberAttempts: (space: number, id: number) => ["member", "quizzes", space, id, "attempts"] as const,
};

export const quizStaffApi = {
  list: (space: number, archived = false, page = 1) =>
    staffRequest<CountedList<QuizSummary>>(`${base(space)}${pageQuery(new URLSearchParams(archived ? { archived: "1" } : {}), page)}`),
  get: (space: number, id: number) => staffRequest<QuizStaff>(`${base(space)}/${id}`),
  create: (space: number, input: QuizInput) => staffRequest<QuizStaff>(base(space), json("POST", input)),
  update: (space: number, id: number, input: Partial<QuizInput>) => staffRequest<QuizStaff>(`${base(space)}/${id}`, json("PATCH", input)),
  archive: (space: number, id: number, archived: boolean) => staffRequest<QuizStaff>(`${base(space)}/${id}/archive`, json(archived ? "POST" : "DELETE")),
  preview: (space: number, schema: FormSchemaV2) => staffRequest<{ schema: FormSchemaV2; member_schema: FormSchemaV2 }>(`${base(space)}/preview`, json("POST", { schema })),
  versions: (space: number, id: number) => staffRequest<{ current: number; results: VersionRow[] }>(`${base(space)}/${id}/versions`),
  diff: (space: number, id: number, from: number, to: number) => staffRequest<SchemaDiff>(`${base(space)}/${id}/versions/diff?from=${from}&to=${to}`),
  results: (space: number, id: number) => staffRequest<QuizResults>(`${base(space)}/${id}/results`),
  attempts: (space: number, id: number, filters: AttemptFilters, page: number) => {
    const params = attemptParams(filters);
    if (page > 1) params.set("page", String(page));
    return staffRequest<AttemptPage>(`${base(space)}/${id}/attempts${params.size ? `?${params}` : ""}`);
  },
  exportAttempts: (space: number, id: number, filters: AttemptFilters) => {
    const params = attemptParams(filters);
    return saveStaffDownload(`${base(space)}/${id}/attempts/export${params.size ? `?${params}` : ""}`, `quiz-${id}-attempts.csv`);
  },
  attempt: (space: number, id: number) => staffRequest<AttemptDetail>(`/admin/makerspaces/${space}/quiz-attempts/${id}`),
  grade: (space: number, id: number, scores: Record<string, number>) => staffRequest<StaffAttempt>(`/admin/makerspaces/${space}/quiz-attempts/${id}/grade`, json("POST", { scores })),
};

export const quizMemberApi = {
  list: (space: number, search = "", page = 1) => memberRequest<CountedList<MemberQuiz>>(
    `/member/makerspaces/${space}/quizzes${pageQuery(new URLSearchParams(search ? { search } : {}), page)}`,
  ),
  get: (space: number, id: number) => memberRequest<MemberQuiz>(`/member/makerspaces/${space}/quizzes/${id}`),
  attempts: (space: number, id: number) => memberRequest<{ attempts_left: number | null; results: MemberAttempt[]; archived?: boolean }>(`/member/makerspaces/${space}/quizzes/${id}/attempts`),
  // `revision` is the one the member read: a test edited since then answers 409 `quiz_changed` and uses no attempt (decision 1133).
  submit: (space: number, id: number, answers: Record<string, unknown>, revision?: number, operationId: string = crypto.randomUUID()) =>
    memberRequest<MemberAttempt>(`/member/makerspaces/${space}/quizzes/${id}/attempts`, {
      ...json("POST", { answers, revision }), headers: { "Idempotency-Key": operationId },
    }),
};

export const newQuizSchema = (): FormSchemaV2 => ({
  schema_version: 2, form_id: "quiz", revision: 1, questions: [], quiz: { pass_mark_percent: 70, max_attempts: null, show_results: "score" },
});
