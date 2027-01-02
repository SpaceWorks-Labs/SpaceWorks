import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { FormBuilderV2 } from "./FormBuilderV2";
import { MemberQuizzes } from "./MemberQuizzes";
import { QuestionEditor } from "./QuestionEditor";
import { QuizVersions } from "./QuizVersions";
import { newQuizSchema, quizStaffApi } from "./quizApi";
import type { FormSchemaV2, Question } from "./types";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(),
}));

function Harness({ initial }: { initial: Question }) {
  const [question, setQuestion] = useState(initial);
  return <QuestionEditor question={question} earlier={[]} onChange={setQuestion} />;
}

const choice = (): Question => ({ id: "c", type: "single_choice", label: "Pick", options: [{ id: "a", label: "A" }, { id: "b", label: "B" }] } as Question);
const clientFor = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

beforeEach(() => { vi.mocked(memberRequest).mockReset(); });
afterEach(() => vi.restoreAllMocks());

describe("forms line-web-02 r2 regressions", () => {
  it("P7-F5 currency chips refuse a blank or duplicate code", () => {
    render(<Harness initial={{ id: "m", type: "money", label: "Fee", money: { currencies: ["USD"] } } as Question} />);
    const input = screen.getByLabelText("Currency code");
    const add = screen.getByRole("button", { name: "Add currency" });
    expect(add).toBeDisabled();
    fireEvent.change(input, { target: { value: "usd" } });
    expect(add).toBeDisabled();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getAllByRole("button", { name: /Remove currency/ })).toHaveLength(1);
    fireEvent.change(input, { target: { value: "eur" } });
    expect(add).toBeEnabled();
    fireEvent.click(add);
    expect(screen.getByRole("button", { name: "Remove currency EUR" })).toBeVisible();
    expect(screen.getAllByRole("button", { name: /Remove currency/ })).toHaveLength(2);
  });

  it("P7-F7b gives option and revision buttons distinct names", async () => {
    render(<Harness initial={choice()} />);
    expect(screen.getByRole("button", { name: "Remove option 1" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Remove option 2" })).toBeVisible();
    expect(screen.getByRole("checkbox", { name: "Other text for option 2" })).toBeVisible();
    vi.spyOn(quizStaffApi, "versions").mockResolvedValue({ current: 3,
      results: [3, 2, 1].map(revision => ({ revision, created_at: "2026-11-01T09:00:00Z", created_by: null })) });
    render(<QueryClientProvider client={clientFor()}><QuizVersions makerspaceId={3} quizId={7} /></QueryClientProvider>);
    expect(await screen.findByRole("button", { name: "Compare with current: revision 2" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Compare with current: revision 1" })).toBeVisible();
  });

  it("P7-F8 a duplicated question drops its saved-detail and print mappings", () => {
    const schema: FormSchemaV2 = { ...newQuizSchema(), questions: [{ id: "q1", type: "short_text", label: "Phone", profile_field_key: "phone", printable: true } as Question] };
    const onChange = vi.fn();
    render(<FormBuilderV2 value={schema} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Duplicate Phone" }));
    const next = onChange.mock.calls[0][0] as FormSchemaV2;
    expect(next.questions).toHaveLength(2);
    expect(next.questions[1].id).not.toBe("q1");
    expect(next.questions[1].profile_field_key).toBeUndefined();
    expect(next.questions[1].printable).toBeUndefined();
    expect(next.questions[0].profile_field_key).toBe("phone");
  });

  it("P7-F9 the temporary result disappears once its history row arrives", async () => {
    const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
    const attempt = { id: 9, number: 1, status: "passed", submitted_at: "2026-11-03T16:00:00Z", result: { status: "passed" } };
    let submitted = false;
    vi.mocked(memberRequest).mockImplementation(async (path, options) => {
      if (options?.method === "POST") { submitted = true; return attempt; }
      if (path.endsWith("/attempts")) return { attempts_left: null, results: submitted ? [attempt] : [] };
      if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
      return { ...quiz, schema: newQuizSchema() };
    });
    render(<QueryClientProvider client={clientFor()}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
    const submit = await screen.findByRole("button", { name: "Submit answers" });
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.click(submit);
    expect(await screen.findByRole("heading", { name: "Your attempts" })).toBeVisible();
    expect(screen.queryByRole("list", { name: "Your result" })).toBeNull();
    expect(screen.getAllByText("Attempt 1")).toHaveLength(1);
  });

  it("P7-F10 keeps the search input mounted while a search is in flight or cleared", async () => {
    const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
    vi.mocked(memberRequest).mockImplementation((path: string) => path.includes("search=") ? new Promise(() => {})
      : Promise.resolve({ count: 40, next: "/next", previous: null, results: [quiz] }));
    render(<QueryClientProvider client={clientFor()}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
    const input = await screen.findByLabelText("Find a test by title");
    fireEvent.change(input, { target: { value: "zzz" } });
    await new Promise(resolve => setTimeout(resolve, 50));
    expect(screen.getByLabelText("Find a test by title")).toBe(input);
    expect(input).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "" } });
    expect(await screen.findByText("Shop safety")).toBeVisible();
    expect(screen.getByLabelText("Find a test by title")).toBe(input);
    expect(within(document.body).getByLabelText("Find a test by title")).toBeInTheDocument();
  });
});
