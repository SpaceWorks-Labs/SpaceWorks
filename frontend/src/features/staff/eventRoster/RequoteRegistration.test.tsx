import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { RequoteRegistration } from "./RequoteRegistration";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn(() => Promise.resolve({})) }));
vi.mock("../eventsRegistrationApi", () => ({ invalidateRegistrationViews: vi.fn() }));
vi.mock("../eventUi", () => ({ eventErrorText: () => "error" }));

const row = { id: 7, event_id: 3, name: "Asha", email: "a@example.test", phone: "", status: "waitlisted" as const,
  payment: null, created_at: "2026-01-01T00:00:00Z", quoted_currency: "inr" };

function show(outdated: boolean) {
  return render(<QueryClientProvider client={new QueryClient()}>
    <RequoteRegistration row={{ ...row, quote_outdated: outdated }} makerspaceId={1} eventId={3} />
  </QueryClientProvider>);
}

describe("RequoteRegistration", () => {
  beforeEach(() => vi.mocked(staffRequest).mockClear());

  it("says nothing while the quote is current", () => {
    expect(show(false).container.textContent).toBe("");
  });

  it("sends the price staff enter for an outdated quote", async () => {
    show(true);
    expect(screen.getByText(/quoted in INR/)).toBeTruthy();
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "6" } });
    fireEvent.click(screen.getByRole("button", { name: "Quote again" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/api/v1/admin/event-registrations/7/requote/", { method: "POST", body: JSON.stringify({ amount: "6" }) }));
  });
});
