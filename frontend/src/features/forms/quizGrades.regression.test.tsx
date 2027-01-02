import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { QuizAttempts } from "./QuizAttempts";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

it("keeps blanks and out-of-range scores unsaved, then clears the draft on attempt switch", async () => {
  const row = (id: number, member_name: string) => ({ id, number: 1, member_name, status: "pending_review",
    submitted_at: "2026-12-01T00:00:00Z", quiz_revision: 1, result: { pending_ids: ["q1"] } });
  const first = row(1, "Ada");
  const second = row(2, "Sam");
  const schema = { ...newQuizSchema(), questions: [{ id: "q1", label: "Safe setup", type: "short_text", quiz: { points: 5 } }] };
  vi.mocked(staffRequest).mockImplementation(async path => path.endsWith("/attempts")
    ? { count: 2, next: null, previous: null, results: [first, second] }
    : { ...(path.endsWith("/1") ? first : second), schema, answers: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><QuizAttempts makerspaceId={1} quizId={4} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Review attempt 1 by Ada" }));
  const points = await screen.findByRole("spinbutton", { name: "Points awarded for Safe setup" });
  const save = screen.getByRole("button", { name: "Save grades" });
  fireEvent.change(points, { target: { value: "99" } });
  expect(save).toBeDisabled();
  expect(points).toHaveAttribute("aria-invalid", "true");
  fireEvent.change(points, { target: { value: "" } });
  expect(points).toHaveValue(null);
  expect(save).toBeDisabled();
  fireEvent.change(points, { target: { value: "3" } });
  expect(save).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Review attempt 1 by Sam" }));
  expect(await screen.findByRole("spinbutton", { name: "Points awarded for Safe setup" })).toHaveValue(null);
  expect(screen.getByRole("button", { name: "Save grades" })).toBeDisabled();
});
