import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest } from "../../lib/api";
import { MemberAdmission } from "./MemberAdmission";
import type { AdmissionRequest } from "./membershipAdmissionApi";
import { expectNoA11yViolations } from "../../test/axe";

vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../lib/api")>()), memberRequest: vi.fn() }));

const FORM = {
  request_id: 21, state: "accepted_awaiting_form", editable: true, form_due_at: "2026-12-01T12:00:00Z", form_completed_at: null,
  schema: [{ id: "why", label: "Why join?", type: "short_text", options: [], required: true }], answers: null,
};
const accepted: AdmissionRequest = { id: 21, state: "accepted_awaiting_form", form_due_at: "2026-12-01T12:00:00Z", expires_at: "2026-12-01T12:00:00Z" };

function show(request: AdmissionRequest) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["member", "memberships"], {});
  const view = render(<QueryClientProvider client={client}><MemberAdmission makerspaceId={7} request={request} /></QueryClientProvider>);
  return { client, ...view };
}

beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

describe("request-first: the form owed after acceptance (decision 975)", () => {
  it("loads the form, asks for required answers, then sends them to the member form route", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) => (init?.method === "PUT" ? { id: 21, state: "requested" } : FORM) as never);
    const { client, container } = show(accepted);
    expect(screen.getByRole("heading", { name: "Complete your membership form" })).toBeVisible();
    expect(await screen.findByLabelText(/Why join/)).toBeVisible();
    expect(screen.getByText(/Please complete your membership form by/)).toBeVisible();
    await expectNoA11yViolations(container);
    // The browser would stop an empty required field itself; submit the form directly to exercise our own validation.
    fireEvent.submit(screen.getByRole("form", { name: "Complete your membership form" }));
    expect(await screen.findByText("This question is required.")).toBeVisible();
    expect(vi.mocked(memberRequest).mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
    fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "To build things" } });
    fireEvent.click(screen.getByRole("button", { name: "Send my form" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/admission/form", {
      method: "PUT", body: JSON.stringify({ application_answers: { why: "To build things" } }),
    }));
    await waitFor(() => expect(client.getQueryState(["member", "memberships"])?.isInvalidated).toBe(true));
  });

  it("explains an overdue form in words", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "PUT") throw new StructuredApiError(400, { code: "membership_form_overdue", detail: "x" });
      return FORM as never;
    });
    show(accepted);
    fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Too late" } });
    fireEvent.click(screen.getByRole("button", { name: "Send my form" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The time to complete this form has passed");
  });

  it("shows a hold with the team's note and still allows cancelling", () => {
    show({ id: 22, state: "held", hold_note: "Waiting for a reference", hold_until: null });
    expect(screen.getByRole("heading", { name: "Your application is on hold" })).toBeVisible();
    expect(screen.getByText(/Waiting for a reference/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Cancel application" })).toBeEnabled();
  });
});
