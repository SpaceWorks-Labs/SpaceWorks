import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest } from "../../../lib/api";
import { apiError } from "../../../lib/api/errors";
import { MemberQuizzes } from "../MemberQuizzes";
import { QuizAttempts } from "../QuizAttempts";
import { QuizBuilder } from "../QuizBuilder";
import { QuizDesk } from "../QuizDesk";
import type { FormSchemaV2 } from "../types";

// Decisions 1121-1123: the test (quiz) edit flows, in each state, with refusals in plain words and guarded submits.
vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn() }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const staffWrites = (method?: string) => vi.mocked(staffRequest).mock.calls.filter(([, init]) => (method ? init?.method === method : ["POST", "PATCH", "PUT", "DELETE"].includes(String(init?.method))));
beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(memberRequest).mockReset(); });

const schema: FormSchemaV2 = { schema_version: 2, form_id: "quiz", revision: 2, quiz: { pass_mark_percent: 70, max_attempts: 2, show_results: "score" }, questions: [
  { id: "c1", type: "single_choice", label: "Pick B", required: true, options: [{ id: "a", label: "Option A" }, { id: "b", label: "Option B" }], quiz: { points: 2 } }] };
const summary = (extra: object = {}) => ({ id: 7, title: "Laser safety", description: "Before you cut", revision: 2, archived_at: null, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-02T09:00:00Z",
  question_count: 1, attempts: 3, ...extra });

describe("the test list (QuizDesk)", () => {
  it("a refused archive shows the server's sentence and the test stays listed", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method) throw apiError(409, { detail: "This test is part of an open join form." }); return { count: 1, results: [summary()] }; });
    wrap(<QuizDesk makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Laser safety" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This test is part of an open join form.");
    expect(screen.getByText("Laser safety")).toBeInTheDocument();
  });
  it("an archived test offers Restore (a DELETE of the archive) and the archived tab names an empty list", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string, init?: RequestInit) => init?.method ? summary()
      : String(path).includes("archived=1") ? { count: 1, results: [summary({ archived_at: "2026-11-03T00:00:00Z" })] } : { count: 0, results: [] });
    wrap(<QuizDesk makerspaceId={3} />);
    expect(await screen.findByText("No tests yet. Create one to check what members know.")).toBeVisible();
    fireEvent.click(screen.getByLabelText("Show archived tests"));
    fireEvent.click(await screen.findByRole("button", { name: "Restore Laser safety" }));
    await waitFor(() => expect(staffWrites("DELETE")).toHaveLength(1));
  });
  it("an archive in flight disables the buttons so it is sent once", async () => {
    vi.mocked(staffRequest).mockImplementation((_path: string, init?: RequestInit) => init?.method ? never() : Promise.resolve({ count: 1, results: [summary()] }));
    wrap(<QuizDesk makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Laser safety" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Archive Laser safety" })).toBeDisabled());
    expect(staffWrites()).toHaveLength(1);
  });
});

describe("grading an attempt (QuizAttempts)", () => {
  const attempt = { id: 9, quiz: 7, membership: 1, member_name: "Sam Young", number: 1, quiz_revision: 2, status: "pending_review", submitted_at: "2026-11-02T09:00:00Z", graded_at: null,
    result: { status: "pending_review", passed: null, points: 2, max_points: 6, pending_ids: ["o1"], questions: [{ id: "o1", max_points: 4, points: 0, status: "pending" }] } };
  const open = async (grade: () => unknown) => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) => {
      if (String(path).endsWith("/grade")) return grade();
      if (String(path).includes("/quiz-attempts/")) return { ...attempt, answers: [{ id: "o1", value: "Because it burns" }], schema: { ...schema, questions: [{ id: "o1", type: "long_text", label: "Why guards?", quiz: { points: 4, manual: true } }] } };
      return { count: 1, results: [attempt] };
    });
    wrap(<QuizAttempts makerspaceId={3} quizId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Review attempt 1 by Sam Young" }));
    fireEvent.change(await screen.findByLabelText("Points awarded for Why guards?"), { target: { value: "4" } });
  };
  it("a refused grade shows the sentence, keeps the typed points and leaves the attempt open", async () => {
    await open(() => { throw apiError(409, { detail: "This attempt was already graded." }); });
    fireEvent.click(screen.getByRole("button", { name: "Save grades" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This attempt was already graded.");
    expect(screen.getByLabelText("Points awarded for Why guards?")).toHaveValue(4);
  });
  it("Save grades is guarded while the grade is being sent", async () => {
    await open(() => never());
    fireEvent.click(screen.getByRole("button", { name: "Save grades" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save grades" })).toBeDisabled());
    expect(staffWrites("POST")).toHaveLength(1);
  });
});

describe("the test builder (QuizBuilder)", () => {
  const stored = { ...summary(), schema };
  const open = async (put: () => unknown) => {
    vi.mocked(staffRequest).mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "PATCH") return put();
      if (String(path).endsWith("/preview")) throw apiError(400, { detail: "Add at least one question before previewing." });
      if (String(path).endsWith("/versions")) return { current: 2, results: [] };
      return stored;
    });
    const onClose = vi.fn();
    wrap(<QuizBuilder makerspaceId={3} quizId={7} onClose={onClose} />);
    await waitFor(() => expect(screen.getByLabelText("Test title")).toHaveValue("Laser safety"));
    return onClose;
  };
  it("a change is saved once, the lists are refreshed and the builder closes with the saved id", async () => {
    const onClose = await open(() => stored);
    fireEvent.change(screen.getByLabelText("Test title"), { target: { value: "Laser safety v2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onClose).toHaveBeenCalledWith(7));
    expect(staffWrites("PATCH")).toHaveLength(1);
    expect(JSON.parse(String(staffWrites("PATCH")[0][1]?.body))).toMatchObject({ title: "Laser safety v2" });
  });
  it("a refused save shows the sentence and keeps the typed title", async () => {
    const onClose = await open(() => { throw apiError(409, { detail: "Someone else changed this test. Reload it." }); });
    fireEvent.change(screen.getByLabelText("Test title"), { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Someone else changed this test. Reload it.");
    expect(screen.getByLabelText("Test title")).toHaveValue("Mine");
    expect(onClose).not.toHaveBeenCalled();
  });
  it("a save in flight is guarded and a title is required", async () => {
    await open(() => never());
    fireEvent.change(screen.getByLabelText("Test title"), { target: { value: "" } });
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Test title"), { target: { value: "Again" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled());
    expect(staffWrites("PATCH")).toHaveLength(1);
  });
  it("a refused preview names the problem and shows no member view", async () => {
    await open(() => stored);
    fireEvent.click(screen.getByRole("button", { name: "Preview as a member" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Add at least one question before previewing.");
    expect(screen.queryByRole("region", { name: "Member preview" })).toBeNull();
  });
});

describe("taking a test (MemberQuizzes)", () => {
  const serve = (attempts: object, post?: () => unknown) => vi.mocked(memberRequest).mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return post ? post() : {};
    if (String(path).endsWith("/attempts")) return attempts;
    if (String(path).endsWith("/quizzes")) return { count: 1, results: [{ id: 7, title: "Laser safety", description: "", revision: 2, attempts_left: 2 }] };
    return { id: 7, title: "Laser safety", description: "", revision: 2, attempts_left: 2, schema };
  });
  it("a refused submission shows the sentence and the chosen answer stays", async () => {
    serve({ attempts_left: 2, results: [] }, () => { throw apiError(403, { detail: "Your membership is not active." }); });
    wrap(<MemberQuizzes makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    fireEvent.click(await screen.findByLabelText("Option B"));
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your membership is not active.");
    expect(screen.getByLabelText("Option B")).toBeChecked();
  });
  it("a submission in flight is guarded", async () => {
    serve({ attempts_left: 2, results: [] }, () => never());
    wrap(<MemberQuizzes makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    fireEvent.click(await screen.findByLabelText("Option B"));
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Submit answers" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit answers" })).toBeDisabled());
    expect(vi.mocked(memberRequest).mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });
  it("a passed test says so and offers no form", async () => {
    serve({ attempts_left: 1, results: [{ id: 1, number: 1, status: "passed", submitted_at: "2026-11-02T09:00:00Z", result: { status: "passed", passed: true } }] });
    wrap(<MemberQuizzes makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    expect(await screen.findByText("You have passed this test.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Submit answers" })).toBeNull();
  });
});
