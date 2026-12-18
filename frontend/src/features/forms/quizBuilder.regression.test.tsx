import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError, staffRequest } from "../../lib/api";
import { ConditionEditor } from "./ConditionEditor";
import { QuizBuilder } from "./QuizBuilder";
import { newQuizSchema, quizKeys } from "./quizApi";
import { QuestionInput } from "./QuestionInput";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

it("keeps the editor closed when the saved test cannot be loaded", async () => {
  const error = new StructuredApiError(403, { code: "permission_denied" });
  vi.mocked(staffRequest).mockRejectedValue(error);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><QuizBuilder makerspaceId={3} quizId={7} onClose={() => undefined} /></QueryClientProvider>);
  await waitFor(() => expect(client.getQueryState(quizKeys.one(3, 7))?.error).toMatchObject({ status: 403, code: "permission_denied" }));
  expect(screen.queryByRole("textbox", { name: "Test title" })).toBeNull();
  expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
});

it("puts required preview answers outside the save form", async () => {
  const schema = { ...newQuizSchema(), questions: [{ id: "q1", label: "Explain your answer", type: "short_text", required: true }] };
  vi.mocked(staffRequest).mockImplementation(async path => path.endsWith("/preview") ? { member_schema: schema } :
    path.endsWith("/versions") ? { current: 1, results: [] } : { title: "Tool safety", description: "", id: 7, schema });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><QuizBuilder makerspaceId={3} quizId={7} onClose={() => undefined} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Preview as a member" }));
  const input = await screen.findByRole("textbox", { name: "Explain your answer" });
  expect(input).toBeRequired();
  expect(input.closest("form")).toBeNull();
  expect((screen.getByRole("form", { name: "Test builder" }) as HTMLFormElement).checkValidity()).toBe(true);
});

it("names the Other text control separately from the question", () => {
  render(<QuestionInput question={{ id: "q1", label: "Preferred stock", type: "single_choice", options: [{ id: "other", label: "Other", other: true }] }}
    value={{ option_id: "other" }} onChange={() => undefined} />);
  expect(screen.getByRole("textbox", { name: "Describe your other choice" })).toBeVisible();
});

it("keeps a decimal condition draft until the number can be committed", () => {
  const onChange = vi.fn();
  render(<ConditionEditor earlier={[{ id: "score", label: "Score", type: "number" }]}
    value={{ field_id: "score", op: "gt", value: 1 }} onChange={onChange} />);
  const input = screen.getByRole("textbox", { name: "Value" });
  fireEvent.change(input, { target: { value: "1." } });
  expect(input).toHaveValue("1.");
  expect(onChange).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "1.5" } });
  expect(onChange).toHaveBeenCalledExactlyOnceWith({ field_id: "score", op: "gt", value: 1.5 });
});
