import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest } from "../../lib/api";
import { MemberQuizzes } from "./MemberQuizzes";
import { QuizDesk } from "./QuizDesk";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  {node}</QueryClientProvider>);
const summary = (id: number, title: string) => ({ id, title, description: "", revision: 1, archived_at: null,
  created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", question_count: 1, attempts: 0 });
const results = { quiz_id: 1, revision: 1, attempts: 0, passed: 0, failed: 0, pending_review: 0, average_percent: null, questions: [] };

beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(memberRequest).mockReset(); });

// line-web-02-r2 F15 (decision 2094): the quiz lists page through the standard envelope instead of a `truncated` cap.
describe("quiz lists page", () => {
  it("the staff desk asks for page 2 and shows its rows", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) => path.includes("page=2")
      ? { count: 25, next: null, previous: "/p1", results: [summary(2, "Second page test")] }
      : { count: 25, next: "/p2", previous: null, results: [summary(1, "First page test")] });
    wrap(<QuizDesk makerspaceId={7} />);
    expect(await screen.findByText("First page test")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Second page test")).toBeVisible();
    expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/7/quizzes?page=2");
  });

  it("the member list asks for page 2 and keeps the search field", async () => {
    const quiz = (id: number, title: string) => ({ id, title, description: "", revision: 1, attempts_left: null, archived: false });
    vi.mocked(memberRequest).mockImplementation(async (path: string) => path.includes("page=2")
      ? { count: 25, next: null, previous: "/p1", results: [quiz(2, "Later test")] }
      : { count: 25, next: "/p2", previous: null, results: [quiz(1, "Early test")] });
    wrap(<MemberQuizzes makerspaceId={7} />);
    expect(await screen.findByText("Early test")).toBeVisible();
    expect(screen.getByLabelText("Find a test by title")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Later test")).toBeVisible();
    expect(vi.mocked(memberRequest)).toHaveBeenCalledWith("/member/makerspaces/7/quizzes?page=2");
  });
});

// line-web-02-r2 F14 (P7-F7): "Back to tests" returns focus to the control that opened the view, never <body>.
describe("back to tests focus", () => {
  it("the staff desk refocuses the row's Results button", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) => path.endsWith("/results") ? results
      : { count: 1, next: null, previous: null, results: [summary(1, "Shop safety")] });
    wrap(<QuizDesk makerspaceId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Results of Shop safety" }));
    fireEvent.click(await screen.findByRole("button", { name: "Back to tests" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Results of Shop safety" })).toHaveFocus());
  });

  it("the member list refocuses the test's Open button", async () => {
    const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null, archived: false };
    vi.mocked(memberRequest).mockImplementation(async (path: string) => {
      if (path.endsWith("/attempts")) return { attempts_left: null, results: [] };
      if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
      return { ...quiz, schema: newQuizSchema() };
    });
    wrap(<MemberQuizzes makerspaceId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
    fireEvent.click(await screen.findByRole("button", { name: "Back to tests" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Open Shop safety" })).toHaveFocus());
    expect(document.activeElement).not.toBe(document.body);
  });
});
