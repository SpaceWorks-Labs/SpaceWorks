import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest, StructuredApiError } from "../../lib/api";
import { expectNoA11yViolations } from "../../test/axe";
import { conditionMatches } from "./conditions";
import { FormBuilderV2 } from "./FormBuilderV2";
import { FormV2Fields } from "./FormV2Fields";
import { MemberQuizzes } from "./MemberQuizzes";
import { newQuizSchema, type QuizStaff } from "./quizApi";
import { QuizAttempts } from "./QuizAttempts";
import { QuizDesk } from "./QuizDesk";
import { formItems } from "./sections";
import type { FormSchemaV2, FormState } from "./types";

vi.mock("../../lib/api", async (original) => ({
  ...(await original<typeof import("../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const empty: FormState = { answers: {}, derivations: {}, save_choices: {}, saved_detail_versions: {} };
const summary = { id: 7, title: "Laser safety", description: "Before you cut", revision: 2, archived_at: null, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-02T09:00:00Z", question_count: 2, attempts: 3 };
const memberSchema: FormSchemaV2 = { schema_version: 2, form_id: "quiz", revision: 2, quiz: { pass_mark_percent: 70, max_attempts: 2, show_results: "score" }, questions: [
  { id: "c1", type: "single_choice", label: "Pick B", required: true, options: [{ id: "a", label: "Option A" }, { id: "b", label: "Option B" }], quiz: { points: 2 } },
  { id: "s1", type: "linear_scale", label: "Confidence", scale: { min: 1, max: 3, min_label: "Low", max_label: "High" }, quiz: { points: 1 } },
] };

beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); });

describe("renderer for the new question types", () => {
  const schema: FormSchemaV2 = { schema_version: 2, form_id: "f", revision: 1, sections: [
    { id: "d1", before: "scale", heading: "", kind: "description", body: "Read carefully." },
    { id: "i1", before: "scale", heading: "", kind: "image", image_url: `${window.location.origin}/a.png`, alt: "A laser" },
  ], questions: [
    { id: "scale", type: "linear_scale", label: "Rate it", scale: { min: 1, max: 5, min_label: "Bad", max_label: "Good" } },
    { id: "star", type: "rating", label: "Stars", scale: { max: 4 } },
    { id: "pick", type: "dropdown", label: "Machine", options: [{ id: "x", label: "Laser" }, { id: "y", label: "Saw" }] },
    { id: "grid", type: "grid_single", label: "Grid", grid: { rows: [{ id: "r1", label: "Row one" }], columns: [{ id: "c1", label: "Col one" }, { id: "c2", label: "Col two" }] } },
    { id: "multi", type: "grid_multi", label: "Checks", grid: { rows: [{ id: "r1", label: "Row one" }], columns: [{ id: "c1", label: "Col one" }, { id: "c2", label: "Col two" }] } },
    { id: "when", type: "time", label: "Time" },
    { id: "sign", type: "signature", label: "Consent", consent: { statement: "I accept the rules." } },
  ] };

  function Demo() {
    const [state, setState] = useState<FormState>(empty);
    return <><FormV2Fields schema={schema} value={state} onChange={setState} allowSavedDetails={false} showDisclosure={false} /><output data-testid="answers">{JSON.stringify(state.answers)}</output></>;
  }

  it("answers in the server's own shapes and is accessible", async () => {
    const { container } = render(<Demo />);
    fireEvent.click(screen.getAllByRole("radio")[3]);
    fireEvent.change(screen.getByLabelText("Machine"), { target: { value: "y" } });
    fireEvent.click(screen.getByLabelText("Row one: Col two", { selector: "input[type=radio]" }));
    const checks = screen.getAllByLabelText("Row one: Col one");
    fireEvent.click(checks[1]);
    fireEvent.change(screen.getByLabelText("Time"), { target: { value: "14:30" } });
    fireEvent.click(screen.getByLabelText("I agree"));
    fireEvent.change(screen.getByLabelText("Type your full name to sign"), { target: { value: "Ada L" } });
    expect(JSON.parse(screen.getByTestId("answers").textContent ?? "{}")).toEqual({
      scale: 4, pick: { option_id: "y" }, grid: { r1: "c2" }, multi: { r1: ["c1"] }, when: "14:30", sign: { typed_name: "Ada L", agreed: true } });
    expect(screen.getByText("Read carefully.")).toBeInTheDocument();
    expect(screen.getByAltText("A laser")).toHaveAttribute("src", `${window.location.origin}/a.png`);
    await expectNoA11yViolations(container);
  });

  it("shows several blocks above one question but only the last heading", () => {
    const form: FormSchemaV2 = { ...schema, sections: [
      { id: "h1", before: "scale", heading: "First" }, { id: "h2", before: "scale", heading: "Second" },
      { id: "d1", before: "scale", heading: "", kind: "description", body: "Body" }] };
    const items = formItems(form, form.questions);
    expect(items.filter(item => item.kind === "section").map(item => item.kind === "section" && item.section.id)).toEqual(["h2", "d1"]);
  });

  it("orders values with greater and less comparisons", () => {
    expect(conditionMatches({ field_id: "scale", op: "gte", value: 4 }, { scale: 4 })).toBe(true);
    expect(conditionMatches({ field_id: "scale", op: "lt", value: 4 }, { scale: 4 })).toBe(false);
    expect(conditionMatches({ field_id: "when", op: "gt", value: "09:00" }, { when: "14:30" })).toBe(true);
    expect(conditionMatches({ field_id: "scale", op: "gt", value: "1" }, { scale: 4 })).toBe(false);
  });
});

describe("test builder", () => {
  function Builder() {
    const [value, setValue] = useState<FormSchemaV2>(newQuizSchema());
    return <><FormBuilderV2 quiz value={value} onChange={setValue} /><output data-testid="schema">{JSON.stringify(value)}</output></>;
  }
  const schemaOut = () => JSON.parse(screen.getByTestId("schema").textContent ?? "{}") as FormSchemaV2;

  it("offers only scorable types, adds a question with points, duplicates and removes it", () => {
    render(<Builder />);
    const types = Array.from(screen.getByLabelText("Question type").querySelectorAll("option")).map(option => option.value);
    expect(types).toContain("grid_single");
    expect(types).not.toContain("file");
    expect(types).not.toContain("money");
    fireEvent.change(screen.getByLabelText("Question type"), { target: { value: "linear_scale" } });
    fireEvent.click(screen.getByRole("button", { name: "Add question" }));
    expect(schemaOut().questions[0]).toMatchObject({ type: "linear_scale", scale: { min: 1, max: 5 }, quiz: { points: 0 } });
    fireEvent.change(screen.getByLabelText("Points"), { target: { value: "3" } });
    expect(schemaOut().questions[0].quiz?.points).toBe(3);
    fireEvent.click(screen.getByRole("button", { name: /Duplicate New question/ }));
    const questions = schemaOut().questions;
    expect(questions).toHaveLength(2);
    expect(questions[1].id).not.toBe(questions[0].id);
    expect(questions[1].label).toBe("New question (copy)");
    expect(questions[1].quiz?.points).toBe(3);
    fireEvent.click(screen.getAllByRole("button", { name: /Delete/ })[0]);
    expect(schemaOut().questions).toHaveLength(1);
  });

  it("stores an answer key typed with the member's own input, and open answers have none", () => {
    render(<Builder />);
    fireEvent.change(screen.getByLabelText("Question type"), { target: { value: "single_choice" } });
    fireEvent.click(screen.getByRole("button", { name: "Add question" }));
    fireEvent.change(screen.getByLabelText("Points"), { target: { value: "2" } });
    fireEvent.click(screen.getByLabelText("First choice", { selector: "input[type=radio]" }));
    expect(schemaOut().questions[0].quiz).toMatchObject({ points: 2, correct: { option_id: "first" } });
    fireEvent.click(screen.getByLabelText("Staff grade this answer by hand"));
    expect(schemaOut().questions[0].quiz).toEqual({ points: 2, manual: true });
  });

  it("adds description and image blocks above a question", () => {
    render(<Builder />);
    fireEvent.click(screen.getByRole("button", { name: "Add question" }));
    fireEvent.click(screen.getByRole("button", { name: "Add description" }));
    fireEvent.click(screen.getByRole("button", { name: "Add image" }));
    expect(schemaOut().sections?.map(section => section.kind)).toEqual(["description", "image"]);
  });
});

describe("staff test desk", () => {
  it("lists tests and archives one", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") return { ...summary, archived_at: "2026-11-03T00:00:00Z", schema: memberSchema } as QuizStaff;
      return { count: 1, results: [summary] };
    });
    wrap(<QuizDesk makerspaceId={3} />);
    expect(await screen.findByText("Laser safety")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Archive Laser safety" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/quizzes/7/archive", expect.objectContaining({ method: "POST" })));
  });

  it("grades an open answer", async () => {
    const attempt = { id: 9, quiz: 7, membership: 1, member_name: "Sam Young", number: 1, quiz_revision: 2, status: "pending_review", submitted_at: "2026-11-02T09:00:00Z", graded_at: null,
      result: { status: "pending_review", passed: null, points: 2, max_points: 6, pending_ids: ["o1"], questions: [{ id: "o1", max_points: 4, points: 0, status: "pending" }] } };
    vi.mocked(staffRequest).mockImplementation(async (path: string) => {
      if (path.endsWith("/grade")) return { ...attempt, status: "passed" };
      if (path.includes("/quiz-attempts/")) return { ...attempt, answers: [{ id: "o1", value: "Because it burns" }], schema: { ...memberSchema, questions: [{ id: "o1", type: "long_text", label: "Why guards?", quiz: { points: 4, manual: true } }] } };
      return { count: 1, results: [attempt] };
    });
    wrap(<QuizAttempts makerspaceId={3} quizId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Review attempt 1 by Sam Young" }));
    expect(await screen.findByText("Because it burns")).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save grades" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Points awarded for Why guards?"), { target: { value: "4" } });
    fireEvent.click(save);
    await waitFor(() => {
      const call = vi.mocked(staffRequest).mock.calls.find(([path]) => String(path).endsWith("/grade"));
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ scores: { o1: 4 } });
    });
  });
});

describe("member tests", () => {
  it("renders nothing when the switch is off or there is no test", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }));
    const off = wrap(<MemberQuizzes makerspaceId={3} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(off.container).toBeEmptyDOMElement();
    vi.mocked(memberRequest).mockReset().mockResolvedValue({ count: 0, results: [] });
    const none = wrap(<MemberQuizzes makerspaceId={4} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(none.container).toBeEmptyDOMElement();
  });

  it("takes a test and submits only the visible answers, then shows the allowed result", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") return { id: 1, number: 1, status: "failed", submitted_at: "2026-11-02T09:00:00Z", result: { status: "failed", passed: false, points: 1, max_points: 3, percent: 33.33 } };
      if (path.endsWith("/attempts")) return { attempts_left: 2, results: [] };
      if (path.endsWith("/quizzes")) return { count: 1, results: [{ id: 7, title: "Laser safety", description: "Before you cut", revision: 2, attempts_left: 2 }] };
      return { id: 7, title: "Laser safety", description: "Before you cut", revision: 2, attempts_left: 2, schema: memberSchema };
    });
    wrap(<MemberQuizzes makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    expect(await screen.findByText("Attempts left", { exact: false })).toBeInTheDocument();
    expect(screen.queryByText(/Shared with/)).not.toBeInTheDocument();
    fireEvent.click(await screen.findByLabelText("Option B"));
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    const confirm = await screen.findByRole("dialog", { name: "Submit this attempt?" });
    expect(within(confirm).getByText("This uses 1 of your 2 attempts.")).toBeVisible();
    expect(vi.mocked(memberRequest).mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(vi.mocked(memberRequest).mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByText(/Score/)).toHaveTextContent("1/3");
    const call = vi.mocked(memberRequest).mock.calls.find(([, init]) => init?.method === "POST");
    expect(call?.[0]).toBe("/member/makerspaces/3/quizzes/7/attempts");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ answers: { c1: { option_id: "b" } }, revision: 2 });
  });

  it("locks the form once every attempt is used", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path: string) => {
      if (path.endsWith("/attempts")) return { attempts_left: 0, results: [{ id: 1, number: 2, status: "failed", submitted_at: "2026-11-02T09:00:00Z", result: { status: "failed", passed: false } }] };
      if (path.endsWith("/quizzes")) return { count: 1, results: [{ id: 7, title: "Laser safety", description: "", revision: 2, attempts_left: 0 }] };
      return { id: 7, title: "Laser safety", description: "", revision: 2, attempts_left: 0, schema: memberSchema };
    });
    wrap(<MemberQuizzes makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    expect(await screen.findByText("You have used every attempt.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit answers" })).not.toBeInTheDocument();
  });
});
