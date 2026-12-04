import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { MemberQuizzes } from "./MemberQuizzes";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(),
}));

it.each([true, false])("blocks submission when a pending review is %s in the initial history", async (initiallyPending) => {
  let pending = initiallyPending;
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
  const review = { id: 1, number: 1, status: "pending_review", submitted_at: "2026-11-03T16:00:00Z",
    result: { status: "pending_review", passed: null } };
  const request = vi.mocked(memberRequest);
  request.mockReset();
  request.mockImplementation(async (path, options) => {
    if (options?.method === "POST") {
      pending = true;
      throw new StructuredApiError(409, { code: "awaiting_review", detail: "Your last attempt is waiting for staff to grade it." });
    }
    if (path.endsWith("/attempts")) return { attempts_left: null, results: pending ? [review] : [] };
    if (path.endsWith("/quizzes")) return { count: 1, results: [quiz], truncated: false };
    return { ...quiz, schema: newQuizSchema() };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
  const submit = await screen.findByRole("button", { name: "Submit answers" });
  if (!initiallyPending) {
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.click(submit);
  }
  expect(await screen.findByText("Your last attempt is waiting for staff to grade it.")).toBeVisible();
  expect(submit).toBeDisabled();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(request.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(initiallyPending ? 0 : 1);
});
