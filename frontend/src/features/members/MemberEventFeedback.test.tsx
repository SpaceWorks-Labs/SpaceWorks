import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { MemberEventFeedback } from "./MemberEventFeedback";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));

it("P4-21 submits an explicit No and refuses an unanswered required question", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ requires_auth: false, certificate: null, survey: {
    title: "Event feedback", questions: [{ id: "q", label: "Would you return?", type: "yes_no", required: true, options: [] }],
  } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemberEventFeedback makerspaceId={1} makerspaceSlug="forge"
    registrationId={9} feedbackPath="/feedback" certificate={null} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Leave feedback" }));
  const submit = await screen.findByRole("button", { name: "Submit feedback" });

  fireEvent.submit(submit.closest("form")!);
  expect(await screen.findByText("This question is required.")).toBeVisible();
  expect(memberRequest).toHaveBeenCalledExactlyOnceWith("/feedback");
  fireEvent.click(screen.getByRole("radio", { name: "No" }));
  fireEvent.click(submit);

  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/feedback",
    { method: "POST", body: JSON.stringify({ answers: { q: false } }) }));
});
