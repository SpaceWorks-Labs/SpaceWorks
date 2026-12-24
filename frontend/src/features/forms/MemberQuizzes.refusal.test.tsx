import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { memberRequest, StructuredApiError } from "../../lib/api";
import { MemberQuizzes } from "./MemberQuizzes";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));

// screens-07 F11: "This question is required." used to stand under a long form with no question marked.
// r2 F4: the reason arrives in the reader's language and is shown as sent.
it("marks the question the server refused and goes to it", async () => {
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
  const schema = { ...newQuizSchema(), questions: [{ id: "q1", label: "Name the exit", type: "short_text" },
    { id: "q2", label: "Pick every safe tool", type: "multi_choice", required: true, options: [{ id: "a", label: "Saw" }, { id: "b", label: "File" }] }] };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(400, { code: ["invalid_form_answers"], detail: ["Invalid answer."], fields: { q2: ["Diese Frage muss beantwortet werden."] } });
    if (path.endsWith("/attempts")) return { attempts_left: null, results: [] };
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    return { ...quiz, schema };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemberQuizzes makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
  const submit = await screen.findByRole("button", { name: "Submit answers" });
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.click(submit);
  const [question] = screen.getAllByRole("group", { name: /Pick every safe tool/ }); // the outer group holds the answers and the message
  await waitFor(() => expect(question).toHaveTextContent("Diese Frage muss beantwortet werden."));
  expect(screen.getByRole("group", { name: /Name the exit/ })).not.toHaveTextContent("Diese Frage muss beantwortet werden.");
  expect(question).toContainElement(document.activeElement as HTMLElement);
  expect(screen.getByText("Some answers need another look. They are marked above.")).toBeVisible();
});
