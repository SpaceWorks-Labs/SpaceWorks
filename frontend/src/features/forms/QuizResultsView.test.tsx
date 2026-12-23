import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { QuizResultsView } from "./QuizResultsView";
import { quizStaffApi, type QuizResults } from "./quizApi";

const empty: QuizResults = {
  quiz_id: 7, revision: 2, attempts: 0, passed: 0, failed: 0, pending_review: 0,
  average_percent: null, questions: [],
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>
    <QuizResultsView makerspaceId={3} quizId={7} />
  </QueryClientProvider>);
}

afterEach(() => vi.restoreAllMocks());

describe("QuizResultsView", () => {
  it("shows a loader while requesting results", () => {
    vi.spyOn(quizStaffApi, "results").mockImplementation(() => new Promise(() => {}));
    mount();
    expect(screen.getByText("Loading results…")).toBeInTheDocument();
    expect(screen.queryByText("No attempts at this revision yet.")).toBeNull();
  });

  it("shows an empty state for a revision with no attempts", async () => {
    vi.spyOn(quizStaffApi, "results").mockResolvedValue(empty);
    mount();
    expect(await screen.findByText("No attempts at this revision yet.")).toBeInTheDocument();
  });

  it("renders schema labels, yes/no choices and a fallback without displaying option IDs", async () => {
    const scored = { answered: 2, correct: 1, incorrect: 1, pending: 0, points: 1, max_points: 2 };
    vi.spyOn(quizStaffApi, "results").mockResolvedValue({
      ...empty, attempts: 2, passed: 1, failed: 1, average_percent: 50,
      questions: [
        { ...scored, id: "q1", label: "Choose a tool", type: "single_choice",
          choices: { "option-17": 1, "removed-42": 1 }, option_labels: { "option-17": "Laser cutter" } },
        { ...scored, id: "q2", label: "Is it safe?", type: "yes_no", choices: { yes: 1, no: 1 }, option_labels: {} },
      ],
    });
    mount();
    expect(await screen.findByText("Laser cutter: 1 · Unknown option: 1")).toBeInTheDocument();
    expect(screen.getByText("Yes: 1 · No: 1")).toBeInTheDocument();
    expect(screen.queryByText(/option-17|removed-42/)).toBeNull();
  });
});
