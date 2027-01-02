import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

// The same form and answers the backend proves acceptable in `test_event_forms.py`.
import event from "../../../../../backend/tests/answer_contracts/fixtures/collaborative-event-form-v2.json";
import accepted from "../../../../../backend/tests/answer_contracts/fixtures/event-registration-requests.json";
import type { FormSchemaV2 } from "../../forms";
import { useTransferRequirements } from "./useTransferRequirements";

const preview = { email_matches: true, custom_form: event.custom_form as FormSchemaV2, host_waiver: null };
function Harness({ onBody }: { onBody: (body: unknown) => void }) {
  const { fields, body } = useTransferRequirements(preview, null);
  return <>{fields}<button type="button" onClick={() => onBody(body())}>Claim</button></>;
}

it("claims a ticket with the form's descriptor, which the server requires, and keeps the id over a retry", () => {
  const onBody = vi.fn();
  render(<Harness onBody={onBody} />);
  const claim = () => fireEvent.click(screen.getByRole("button", { name: "Claim" }));
  claim();
  expect(onBody).toHaveBeenLastCalledWith(null);
  fireEvent.change(screen.getByRole("textbox", { name: /Team name/ }), { target: { value: "Otters" } });
  fireEvent.click(screen.getByRole("radio", { name: "Hardware" }));
  fireEvent.change(screen.getByRole("textbox", { name: /Which board/ }), { target: { value: "ESP32" } });
  fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "2010-05-12" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "I reviewed the event start date used for my age" }));
  claim(); claim();
  const [, first, second] = onBody.mock.calls.map(([body]) => body);
  expect(first).toEqual({ form_payload: { ...accepted.member, operation_id: expect.any(String) } });
  expect(second).toEqual(first);
});
