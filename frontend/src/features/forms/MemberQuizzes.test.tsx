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
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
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

it("retries an unchanged answer set with the same idempotency key", async () => {
  const keys: string[] = [];
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
  const request = vi.mocked(memberRequest);
  request.mockReset();
  request.mockImplementation(async (path, options) => {
    if (options?.method === "POST") {
      keys.push((options.headers as Record<string, string>)["Idempotency-Key"]);
      if (keys.length === 1) throw new TypeError("Lost response");
      return { id: 1, number: 1, status: "failed", submitted_at: "2026-11-03T16:00:00Z", result: { status: "failed" } };
    }
    if (path.endsWith("/attempts")) return { attempts_left: null, results: [] };
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    return { ...quiz, schema: newQuizSchema() };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
  const submit = await screen.findByRole("button", { name: "Submit answers" });
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.click(submit);
  await screen.findByRole("alert");
  fireEvent.click(submit);
  await screen.findByText("Attempt 1");
  expect(keys).toEqual([expect.any(String), keys[0]]);
});

it("opens an archived test's graded attempts without requesting its questions", async () => {
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: 0, archived: true };
  const request = vi.mocked(memberRequest);
  request.mockReset();
  request.mockImplementation(async (path) => {
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    if (path.endsWith("/attempts")) return { attempts_left: 0, archived: true, results: [{
      id: 1, number: 1, status: "passed", submitted_at: "2026-11-03T16:00:00Z", result: { status: "passed" },
    }] };
    throw new StructuredApiError(404, { code: "not_found" });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "View attempts for Shop safety" }));
  expect(await screen.findByText("Passed")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Submit answers" })).toBeNull();
  expect(request.mock.calls.map(([path]) => path)).toEqual(["/member/makerspaces/7/quizzes", "/member/makerspaces/7/quizzes/3/attempts"]);
});

it("opens the test a machine linked to, and brings it into view (persona-fx-workshop F2)", async () => {
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
  vi.mocked(memberRequest).mockReset().mockImplementation(async path => {
    if (path.endsWith("/attempts")) return { attempts_left: null, results: [] };
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    return { ...quiz, schema: newQuizSchema() };
  });
  window.history.replaceState(null, "", "/m/lab/member?test=3#tests");
  try {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
    expect(await screen.findByRole("button", { name: "Submit answers" })).toBeVisible();
    expect(document.getElementById("tests")).toHaveFocus();
  } finally { window.history.replaceState(null, "", "/"); }
});
