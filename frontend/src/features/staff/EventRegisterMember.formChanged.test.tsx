import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// api-contract-r2 F5. The forms and both refusals are the server's own: `test_event_forms.py`, `test_form_refusals.py`.
import refusals from "../../../../backend/tests/answer_contracts/fixtures/form-refusals.json";
import stored from "../../../../backend/tests/answer_contracts/fixtures/event-form-v2.json";
import { apiError } from "../../lib/api/errors";
import { createQueryClient } from "../../lib/queryClient";
import type { VersionedCustomFormSchema } from "../forms/customFormTypes";
import { EventRegisterMember } from "./EventRegisterMember";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

const CHANGED = "The questions or the event date changed, so nothing was saved. The latest form is loaded now: check your answers, then send them again.";
const versionOne = [{ id: "team", label: "Team name", type: "short_text", options: [], required: true }];
const revised = { ...stored.form, revision: 3 };
const loadEvent = vi.fn();
beforeEach(() => { staffRequest.mockReset(); loadEvent.mockReset(); });

function Drawer() {
  const event = useQuery({ queryKey: ["event", 3], queryFn: loadEvent as () => Promise<VersionedCustomFormSchema> });
  return event.data ? <EventRegisterMember makerspaceId={7} eventId={3} audience="accounts" customForm={event.data} disabled={false} /> : null;
}

it.each([
  ["a new revision", stored.form, refusals.old_revision],
  ["a version 1 form that became version 2", versionOne, refusals.version_one_request],
])("reloads the event after %s, says so and keeps what was typed", async (_name, old, refusal) => {
  loadEvent.mockResolvedValueOnce(old).mockResolvedValue(revised);
  staffRequest.mockRejectedValueOnce(apiError(refusal.status, refusal.body)).mockResolvedValue({});
  render(<QueryClientProvider client={createQueryClient()}><Drawer /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Account ID (including a staff-created walk-in)"), { target: { value: "11" } });
  fireEvent.change(screen.getByRole("textbox", { name: /Team name/ }), { target: { value: "Otters" } });
  const software = screen.queryByRole("radio", { name: "Software" });
  if (software) fireEvent.click(software);
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect(await screen.findByText(CHANGED)).toBeVisible();
  await waitFor(() => expect(loadEvent).toHaveBeenCalledTimes(2));
  fireEvent.click(await screen.findByRole("radio", { name: "Software" }));
  expect(screen.getByRole("textbox", { name: /Team name/ })).toHaveValue("Otters");
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(2));
  const body = JSON.parse(staffRequest.mock.calls[1][1].body);
  expect(body.form.revision).toBe(3);
  expect(body.answers).toEqual({ team: "Otters", track: { option_id: "sw" } });
});
