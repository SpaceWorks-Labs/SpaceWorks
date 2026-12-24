import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// What the server stores for each form, and a staff body its serializer accepts: `test_event_forms.py` proves both.
import stored from "../../../../backend/tests/answer_contracts/fixtures/event-form-v2.json";
import accepted from "../../../../backend/tests/answer_contracts/fixtures/event-registration-requests.json";
import type { FormSchemaV2 } from "../forms";
import { EventRegisterMember } from "./EventRegisterMember";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));
beforeEach(() => { staffRequest.mockReset().mockResolvedValue({}); });

function show(form: unknown) {
  render(<QueryClientProvider client={new QueryClient()}>
    <EventRegisterMember makerspaceId={7} eventId={3} audience="accounts" customForm={form as FormSchemaV2} disabled={false} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Account ID (including a staff-created walk-in)"), { target: { value: "11" } });
}

it("shows a version 2 form to staff and saves nothing to the member's account (F2)", async () => {
  show(stored.form);
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect((await screen.findAllByText("This question is required.")).length).toBe(2);
  expect(staffRequest).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: /Team name/ }), { target: { value: "Otters" } });
  fireEvent.click(screen.getByRole("radio", { name: "Software" }));
  fireEvent.change(screen.getByRole("textbox", { name: /School/ }), { target: { value: "Maker College" } });
  expect(screen.queryByRole("checkbox", { name: /Saved details/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  expect(JSON.parse(staffRequest.mock.calls[0][1].body))
    .toEqual({ ...accepted.staff, operation_id: expect.stringMatching(/^[0-9a-f-]{36}$/) });
});

it("says that only the member can give a required age, instead of sending a request the server refuses", () => {
  show(stored.form_with_age);
  expect(screen.getByText(/which only they can give/)).toBeVisible();
  expect(screen.queryByLabelText("Date of birth")).toBeNull();
  expect(screen.getByRole("button", { name: "Register" })).toBeDisabled();
});
