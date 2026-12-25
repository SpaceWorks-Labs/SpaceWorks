import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// api-contract-r2 F3. What the server answers, and bodies its serializer and merge accept: `test_answer_edits.py`.
import accepted from "../../../../backend/tests/answer_contracts/fixtures/registration-answer-edits.json";
import stored from "../../../../backend/tests/answer_contracts/fixtures/registration-answers.json";
import refusals from "../../../../backend/tests/answer_contracts/fixtures/form-refusals.json";
import { apiError } from "../../lib/api/errors";
import { createQueryClient } from "../../lib/queryClient";
import type { VersionedCustomFormSchema } from "../forms/customFormTypes";
import { EventRegistrationAnswers } from "../staff/EventRegistrationAnswers";
import type { EventRegistration } from "../staff/eventsApi";
import { MemberEventAnswers } from "./MemberEventAnswers";
import { readEditableAnswers } from "./registrationAnswers";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request, memberRequest: request }));

const patches = () => request.mock.calls.filter(([, init]) => init?.method === "PATCH").map(([, init]) => JSON.parse(init.body));
const operation_id = expect.stringMatching(/^[0-9a-f-]{36}$/);
let answer: unknown;
let refusal: unknown;
beforeEach(() => {
  refusal = null;
  request.mockReset().mockImplementation((_path, init) => {
    if (init?.method !== "PATCH" || !refusal) return Promise.resolve(answer);
    const error = refusal;
    refusal = null;
    return Promise.reject(error);
  });
});

const show = (node: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{node}</QueryClientProvider>);
async function openAsStaff(data: unknown = stored.staff) {
  answer = data;
  show(<EventRegistrationAnswers row={{ id: 31, name: "Asha" } as EventRegistration} makerspaceId={7} eventId={4}
    schema={stored.staff.form as unknown as VersionedCustomFormSchema} />);
  fireEvent.click(screen.getByRole("button", { name: "Edit answers" }));
  return within(await screen.findByRole("dialog"));
}
async function openAsMember(data: unknown = stored.member) {
  answer = data;
  show(<MemberEventAnswers makerspaceId={7} registrationId={31} status="registered" />);
  fireEvent.click(await screen.findByRole("button", { name: "Change my answers" }));
  return within(await screen.findByRole("dialog"));
}
type Sheet = ReturnType<typeof within>;
const type = (sheet: Sheet, name: RegExp, value: string) => fireEvent.change(sheet.getByRole("textbox", { name }), { target: { value } });
const save = (sheet: Sheet) => fireEvent.click(sheet.getByRole("button", { name: "Save answers" }));

it("staff change one answer and clear another, with a required age stored, and send nothing else", async () => {
  const sheet = await openAsStaff();
  expect(sheet.getByRole("textbox", { name: /Team name/ })).toHaveValue("Otters");
  expect(sheet.getByRole("radio", { name: "Hardware" })).toBeChecked();
  type(sheet, /Team name/, "River otters");
  type(sheet, /School/, "");
  save(sheet);
  await waitFor(() => expect(patches()).toEqual([{ ...accepted.staff, operation_id }]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("tells staff that a private answer is stored, without its words", async () => {
  const sheet = await openAsStaff();
  expect(sheet.getByRole("textbox", { name: /Allergies/ })).toHaveValue("");
  expect(sheet.getByText("An answer is stored. It stays unless you enter a new one.")).toBeVisible();
});

it("asks staff to leave a missing required age to the member", async () => {
  const sheet = await openAsStaff({ ...stored.staff, stored: ["allergy"] });
  expect(sheet.getByText(/which only they can give/)).toBeVisible();
  expect(sheet.getByRole("button", { name: "Save answers" })).toBeDisabled();
});

it("the member changes an answer and clears a private one, and keeps the stored age", async () => {
  const sheet = await openAsMember();
  expect(sheet.getByRole("textbox", { name: /Allergies/ })).toHaveValue("Nuts");
  type(sheet, /Team name/, "River otters");
  type(sheet, /Allergies/, "");
  save(sheet);
  await waitFor(() => expect(patches()).toEqual([{ ...accepted.member, operation_id }]));
  expect(await screen.findByText("Your answers are saved.")).toBeVisible();
});

it("after the questions changed it loads them again, keeps what was typed and sends the new revision", async () => {
  const sheet = await openAsMember();
  type(sheet, /Team name/, "River otters");
  refusal = apiError(refusals.old_revision.status, refusals.old_revision.body);
  answer = { ...stored.member, form: { ...stored.member.form, revision: 3 }, answers: { ...stored.member.answers, school: "New school" } };
  save(sheet);
  expect(await sheet.findByText(/The latest form is loaded now/)).toBeVisible();
  await waitFor(() => expect(sheet.getByRole("textbox", { name: /School/ })).toHaveValue("New school"));
  expect(sheet.getByRole("textbox", { name: /Team name/ })).toHaveValue("River otters");
  save(sheet);
  await waitFor(() => expect(patches()).toHaveLength(2));
  expect(patches()[1]).toEqual({ ...accepted.member, form: { ...accepted.member.form, revision: 3 }, answers: { team: "River otters" }, operation_id });
});

it("offers no change once the server says it is too late, or without questions", async () => {
  answer = { ...stored.member, can_edit: false };
  show(<MemberEventAnswers makerspaceId={7} registrationId={31} status="registered" />);
  await waitFor(() => expect(request).toHaveBeenCalled());
  await Promise.resolve();
  expect(screen.queryByRole("button")).toBeNull();
});

it("after an approval it says that the answers are fixed and whom to ask (api-contract-r3 F1)", async () => {
  answer = { ...stored.member, can_edit: false, closed_by_approval: true };
  show(<MemberEventAnswers makerspaceId={7} registrationId={31} status="registered" />);
  expect(await screen.findByText(/can't change your answers here any more\. To correct something, ask Host Lab\./)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("refuses an answer without the fields the form is filled with", () => {
  expect(readEditableAnswers(stored.member).answers).toEqual(stored.member.answers);
  expect(() => readEditableAnswers({ ...stored.member, answers: undefined })).toThrow();
});
