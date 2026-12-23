import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReimbursementRequest } from "./ReimbursementRequest";

const state = vi.hoisted(() => ({ done: false, available: true, mutateAsync: vi.fn() }));
vi.mock("./api", () => ({
  reimbursementPath: () => "/reimbursement/",
  useApplicantCommand: () => ({ mutate: state.mutateAsync, mutateAsync: state.mutateAsync }),
  useReimbursement: () => ({ data: { available: state.available, request_context: {}, allowed_actions: state.done ? [] : ["submit_request"],
    request: state.done ? { version: 2, state: "requested" } : null } }),
}));
vi.mock("./RequestFields", () => ({ ReimbursementRequestFields: () => null }));
vi.mock("./requestPayload", () => ({ requestState: () => ({}), requestPayload: () => ({}) }));

it("preserves the success message across a refetch that increments the request version", async () => {
  state.mutateAsync.mockImplementation(async () => { state.done = true; return { version: 2, state: "requested" }; });
  const view = <ReimbursementRequest scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} />;
  const { rerender } = render(view);
  fireEvent.click(screen.getByRole("button", { name: "Submit support request" }));
  expect(await screen.findByText("Your request was submitted.")).toBeVisible();
  rerender(<ReimbursementRequest scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} />);
  expect(screen.getByText("Your request was submitted.")).toBeVisible();
  expect(screen.queryByText("Requests are closed for your current participation.")).toBeNull();
});

it("announces the submission in the status node mounted with the editor (line-web-02-r6 F1)", async () => {
  state.done = false;
  state.mutateAsync.mockImplementation(async () => { state.done = true; return { version: 2, state: "requested" }; });
  render(<ReimbursementRequest scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} />);
  const before = screen.getAllByRole("status");
  fireEvent.click(screen.getByRole("button", { name: "Submit support request" }));
  const submitted = await screen.findByText("Your request was submitted.");
  expect(submitted).toHaveAttribute("role", "status");
  expect(before).toContain(submitted);
});

it("shows the unavailable explanation as plain text, not a live region", () => {
  state.done = false;
  state.available = false;
  render(<ReimbursementRequest scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} />);
  expect(screen.getByText("Travel support is unavailable for this event.")).not.toHaveAttribute("role");
  expect(screen.getByRole("status")).toHaveTextContent("");
  state.available = true;
});
