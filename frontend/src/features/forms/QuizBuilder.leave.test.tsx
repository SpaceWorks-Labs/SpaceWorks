import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { QuizBuilder } from "./QuizBuilder";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));
let description = "";
beforeEach(() => { description = ""; vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockImplementation(async path => path.endsWith("/versions") ? { current: 1, results: [] } : { id: 7, title: "Tool safety", description, schema: newQuizSchema() }); });

function show(onClose = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><QuizBuilder makerspaceId={3} quizId={7} onClose={onClose} /></QueryClientProvider>);
  return { client, onClose };
}

// screens-07 X1
it("asks before Close drops edits, and closes at once without any", async () => {
  const { onClose } = show();
  fireEvent.change(await screen.findByLabelText("Test title"), { target: { value: "Laser safety" } });
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(onClose).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog", { name: "Leave without saving?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep editing" }));
  expect(screen.getByLabelText("Test title")).toHaveValue("Laser safety");
  fireEvent.change(screen.getByLabelText("Test title"), { target: { value: "Tool safety" } });
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(onClose).toHaveBeenCalledOnce();
});

// screens-07 X2
it("keeps a typed title when the test is read again", async () => {
  const { client } = show();
  fireEvent.change(await screen.findByLabelText("Test title"), { target: { value: "Laser safety" } });
  description = "Changed elsewhere";
  await client.refetchQueries();
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.filter(([path]) => path.endsWith("/7"))).toHaveLength(2));
  expect(screen.getByLabelText("Test title")).toHaveValue("Laser safety");
});

it("does not save a test while its attempts box holds unreadable text (line-web-04b-r5)", async () => {
  vi.mocked(staffRequest).mockImplementation(async path => path.endsWith("/versions") ? { current: 1, results: [] }
    : { id: 7, title: "Tool safety", description: "", schema: { ...newQuizSchema(), questions: [{ id: "q1", type: "yes_no", label: "Safe?", quiz: { points: 1, correct: true } }] } });
  show();
  const attempts = await screen.findByRole("spinbutton", { name: /Attempts allowed/ });
  // a box already empty gives no change event, so it holds a number before the unreadable text (line-web-04b-r5)
  fireEvent.change(attempts, { target: { value: "2" } });
  Object.defineProperty(attempts, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(attempts, { target: { value: "" } });
  const save = screen.getByRole("button", { name: "Save changes" });
  expect(save).toBeDisabled();
  fireEvent.submit(save.closest("form")!);
  expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => (init as RequestInit | undefined)?.method === "PATCH" || (init as RequestInit | undefined)?.method === "PUT")).toBe(false);
  Object.defineProperty(attempts, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(attempts, { target: { value: "3" } });
  expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
});
