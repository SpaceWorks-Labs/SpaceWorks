import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { EventRegistrationForm } from "./EventRegistrationForm";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest: request, tenantMemberRequest: request }));
// useChargesOn (#184 G5, 14992cc1) reads the tenant: a single space whose events/bookings/loans charge.
vi.mock("../../lib/tenant", async (importOriginal) => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", bootstrap: { charges_tracked: { events: true, bookings: true, loans: true } } }) }));
beforeEach(() => { request.mockReset(); });

it("submits an email-bound invitation without requiring a code", async () => {
  request.mockResolvedValue({ status: "registered" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><EventRegistrationForm makerspaceSlug="lab" publicToken="event"
    audience="invite" waitlist={false} approvalRequired={false} customForm={[]} /></QueryClientProvider>);
  expect(screen.getByLabelText("Invitation code")).not.toBeRequired();
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  // The body is compared as JSON, not as text: the order of its keys is not part of the contract.
  await waitFor(() => expect(request).toHaveBeenCalledWith("lab", "/public/lab/events/event/register/", expect.anything()));
  const [, , init] = request.mock.calls.find(([, path]) => path === "/public/lab/events/event/register/")!;
  expect(JSON.parse(init.body)).toEqual({ website: "", custom_answers: {} });
  expect(await screen.findByRole("heading", { name: "Registration received" })).toBeInTheDocument();
});

// persona-fx-public r4 F2: the server answers invitation_invalid either way; the form words it by what was sent.
it.each([
  ["", "Your account's email address isn't on the invitation list. Enter your invitation code, or ask the organiser."],
  ["WRONG", "That invitation code can't be used. Check it, or ask the organiser for a new one."],
])("a refused invitation with code %j says the matching sentence", async (code, sentence) => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "invitation_invalid", detail: "Invitation not found." }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EventRegistrationForm makerspaceSlug="lab" publicToken="event"
    audience="invite" waitlist={false} approvalRequired={false} customForm={[]} /></QueryClientProvider>);
  if (code) fireEvent.change(screen.getByLabelText("Invitation code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect(await screen.findByText(sentence)).toBeVisible();
});
