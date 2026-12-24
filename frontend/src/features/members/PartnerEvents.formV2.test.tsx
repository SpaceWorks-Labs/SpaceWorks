import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// The real answer of the partner-events endpoint and a body its serializer accepts: `test_event_forms.py` proves both.
import event from "../../../../backend/tests/answer_contracts/fixtures/collaborative-event-form-v2.json";
import accepted from "../../../../backend/tests/answer_contracts/fixtures/event-registration-requests.json";
import repeated from "../../../../backend/tests/answer_contracts/fixtures/registration-repeat.json";
import { StructuredApiError } from "../../lib/api/errors";
import { PartnerEvents } from "./PartnerEvents";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));

const posts = () => request.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(init.body));
let refusals: unknown[] = [];
beforeEach(() => {
  refusals = [];
  request.mockReset().mockImplementation((_path, init) => init?.method !== "POST" ? Promise.resolve([event])
    : refusals.length ? Promise.reject(refusals.shift()) : Promise.resolve({ registration_id: 8, status: "registered" }));
});

async function openForm() {
  render(<QueryClientProvider client={new QueryClient()}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Register…" }));
  return within(await screen.findByRole("dialog"));
}

function fillIn(sheet: ReturnType<typeof within>) {
  fireEvent.change(sheet.getByRole("textbox", { name: /Team name/ }), { target: { value: "Otters" } });
  fireEvent.click(sheet.getByRole("radio", { name: "Hardware" }));
  fireEvent.change(sheet.getByRole("textbox", { name: /Which board/ }), { target: { value: "ESP32" } });
  fireEvent.change(sheet.getByLabelText("Date of birth"), { target: { value: "2010-05-12" } });
  fireEvent.click(sheet.getByRole("checkbox", { name: "I reviewed the event start date used for my age" }));
}

it("shows a version 2 form and sends the body the server accepts, under one operation id over a retry (F1)", async () => {
  refusals = [new StructuredApiError(503, {})];
  const sheet = await openForm();
  expect(sheet.queryByRole("textbox", { name: /Which board/ })).toBeNull();
  fillIn(sheet);
  fireEvent.click(sheet.getByRole("button", { name: "Register" }));
  fireEvent.click(await sheet.findByRole("button", { name: /Try again|Retry/ }));
  await waitFor(() => expect(posts()).toHaveLength(2));
  const [first, second] = posts();
  expect(first).toEqual({ ...accepted.member, host_waiver_accepted: false, operation_id: expect.stringMatching(/^[0-9a-f-]{36}$/) });
  expect(second).toEqual(first);
});

it("puts a missing answer and the server's refusal beside their questions, and gives a changed request a new id", async () => {
  refusals = [new StructuredApiError(400, { code: "invalid_answer", detail: "Invalid answer.", fields: { team: ["Use at least 3 characters."] } })];
  const sheet = await openForm();
  fireEvent.click(sheet.getByRole("button", { name: "Register" }));
  expect(await sheet.findByText("Enter your date of birth.")).toBeVisible();
  expect(posts()).toHaveLength(0);
  fillIn(sheet);
  fireEvent.click(sheet.getByRole("button", { name: "Register" }));
  expect(await sheet.findByText("Use at least 3 characters.")).toBeVisible();
  fireEvent.change(sheet.getByRole("textbox", { name: /Team name/ }), { target: { value: "Otters two" } });
  fireEvent.click(sheet.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(posts()).toHaveLength(2));
  expect(posts()[1].operation_id).not.toBe(posts()[0].operation_id);
});

it("says that the first answers were kept when the place was held already (api-contract-r2 F6)", async () => {
  request.mockImplementation((_path, init) => Promise.resolve(init?.method === "POST" ? repeated : [event]));
  const sheet = await openForm();
  fillIn(sheet);
  fireEvent.click(sheet.getByRole("button", { name: "Register" }));
  expect(await screen.findByText("You are already registered. Your first answers were kept.")).toBeVisible();
});
