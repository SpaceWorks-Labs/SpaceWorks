import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest } from "../../../lib/api";
import { AdmissionFormStep } from "../AdmissionFormStep";
import { ApplicationChanges } from "../ApplicationChanges";
import { MemberAdmission, MemberVouch } from "../MemberAdmission";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
const snapshot = {
  id: 21, state: "changes_requested",
  edit_schema: [{ id: "why", label: "Why join?", type: "short_text" as const, options: [], required: true }],
};
const form = { request_id: 21, schema: snapshot.edit_schema, editable: true };
const key = ["member", "memberships"];
const changesPath = "/memberships/requests/21";
const formPath = "/member/makerspaces/7/admission/form";
const cancelPath = "/member/makerspaces/7/admission/21/cancel";
const vouchPath = "/member/makerspaces/7/admission/ABCD2345/vouch";
const canonical = "This item doesn't exist or you can't access it.";
const moduleOff = "membership is turned off for this makerspace.";
const answerBody = JSON.stringify({ application_answers: { why: "Use the laser" } });

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(key, {});
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

async function expectRefusal(client: QueryClient, status: number, code: string, copy: string) {
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll().at(-1)?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryState(key)?.isInvalidated).toBe(false);
}

beforeEach(() => { request.mockReset(); });

it.each([
  [400, "membership_form_overdue", "The time to complete this form has passed.", "The time to complete this form has passed. Send a new request to join."],
  [400, "membership_form_not_due", "This application is not waiting for your form.", "Your form is not waiting for you any more."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
] as const)("shows admission form refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockImplementation(async (path, options) => {
    expect(path).toBe(formPath);
    if (options?.method === "PUT") throw new StructuredApiError(status, { code, detail });
    return form as never;
  });
  const client = show(<AdmissionFormStep makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Use the laser" } });
  fireEvent.click(screen.getByRole("button", { name: "Send my form" }));
  await expectRefusal(client, status, code, copy);
  expect(screen.getByLabelText(/Why join/)).toHaveValue("Use the laser");
});

it("holds one admission form write pending and retries a service outage", async () => {
  let fail: (error: Error) => void = () => undefined;
  request.mockImplementation((path, options) => {
    expect(path).toBe(formPath);
    if (options?.method !== "PUT") return Promise.resolve(form) as never;
    return new Promise((_resolve, reject) => { fail = reject; });
  });
  const client = show(<AdmissionFormStep makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Use the laser" } });
  fireEvent.click(screen.getByRole("button", { name: "Send my form" }));
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Complete your membership form" }));
  expect(request.mock.calls.filter(([, options]) => options?.method === "PUT")).toEqual([[formPath, { method: "PUT", body: answerBody }]]);
  fail(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(request.mock.calls.filter(([, options]) => options?.method === "PUT")).toEqual([
    [formPath, { method: "PUT", body: answerBody }], [formPath, { method: "PUT", body: answerBody }],
  ]));
});

it("places admission form validation on the rejected answer", async () => {
  request.mockImplementation(async (_path, options) => {
    if (options?.method === "PUT") throw new StructuredApiError(400, { application_answers: { why: ["Give more detail."] } });
    return form as never;
  });
  const client = show(<AdmissionFormStep makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Use the laser" } });
  fireEvent.click(screen.getByRole("button", { name: "Send my form" }));
  await waitFor(() => expect(screen.getByLabelText(/Why join/)).toHaveAccessibleDescription("Give more detail."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("does not offer editing on a read-only admission form", async () => {
  request.mockResolvedValue({ ...form, editable: false });
  show(<AdmissionFormStep makerspaceId={7} />);
  expect(await screen.findByText("Your request was accepted.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Send my form" })).toBeNull();
  expect(request).toHaveBeenCalledExactlyOnceWith(formPath);
});

function openChanges() {
  fireEvent.click(screen.getByRole("button", { name: /Edit my application/ }));
  fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "Use the laser" } });
}

it.each([
  [400, "membership_resubmit_not_allowed", "This application is not waiting for changes.", "This application is not waiting for changes."],
  [400, "membership_request_expired", "This membership application has expired.", "This membership application has expired."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
] as const)("keeps application changes on screen for %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<ApplicationChanges makerspaceId={7} request={snapshot} />);
  openChanges();
  fireEvent.click(screen.getByRole("button", { name: "Send my application back" }));
  await expectRefusal(client, status, code, copy);
  expect(request).toHaveBeenCalledExactlyOnceWith(changesPath, { method: "PATCH", body: answerBody });
  expect(screen.getByLabelText(/Why join/)).toHaveValue("Use the laser");
});

it("cancels editing locally and associates application validation with the answer", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { application_answers: { why: ["Give more detail."] } }));
  const client = show(<ApplicationChanges makerspaceId={7} request={snapshot} />);
  openChanges();
  fireEvent.click(screen.getByRole("button", { name: "Not now" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Edit your application" })).toBeNull());
  expect(request).not.toHaveBeenCalled();
  openChanges();
  fireEvent.click(screen.getByRole("button", { name: "Send my application back" }));
  await waitFor(() => expect(screen.getByLabelText(/Why join/)).toHaveAccessibleDescription("Give more detail."));
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
});

it("holds one application resubmission pending and retries an outage", async () => {
  let fail: (error: Error) => void = () => undefined;
  request.mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
  request.mockResolvedValue({ id: 21, state: "requested" });
  const client = show(<ApplicationChanges makerspaceId={7} request={snapshot} />);
  openChanges();
  fireEvent.click(screen.getByRole("button", { name: "Send my application back" }));
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Edit your application" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(changesPath, { method: "PATCH", body: answerBody });
  fail(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByText("Sent. The team will review your application again.")).toBeVisible();
  expect(request).toHaveBeenNthCalledWith(2, changesPath, { method: "PATCH", body: answerBody });
  expect(client.getQueryState(key)?.isInvalidated).toBe(true);
});

function openCancel() {
  fireEvent.click(screen.getByRole("button", { name: "Cancel application" }));
  return within(screen.getByRole("dialog", { name: "Cancel this application?" }));
}

it("explains cancellation, sends nothing on dismissal, then cancels once and refreshes membership", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "awaiting_payment" }} />);
  const dialog = openCancel();
  expect(dialog.getByText("The team will stop reviewing this application. To join later, you will need to apply again.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Keep my application" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(openCancel().getByRole("button", { name: "Cancel application" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Cancel application" })).toBeDisabled());
  fireEvent.click(screen.getByRole("button", { name: "Cancel application" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(cancelPath, { method: "POST" });
  finish({ id: 21, state: "revoked" });
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
});

it.each([
  [400, "membership_request_terminal", "This application is no longer open.", "This application is no longer open."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
] as const)("explains cancellation refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "awaiting_payment" }} />);
  fireEvent.click(openCancel().getByRole("button", { name: "Cancel application" }));
  await expectRefusal(client, status, code, copy);
});

it("keeps a terminal application read-only and downloads the owner's data", async () => {
  request.mockResolvedValue({ application: "private" });
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL() { return "blob:application"; }
    static revokeObjectURL() {}
  });
  try {
    const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "revoked" }} />);
    expect(screen.queryByRole("button", { name: "Cancel application" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Download application data" }));
    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    expect(request).toHaveBeenCalledExactlyOnceWith("/member/makerspaces/7/admission/export");
    expect(client.getQueryState(key)?.isInvalidated).toBe(false);
  } finally {
    download.mockRestore();
    vi.unstubAllGlobals();
  }
});

it.each([
  [400, "membership_vouching_disabled", "Vouching is disabled for this makerspace.", "Vouching is disabled for this makerspace."],
  [400, "membership_vouch_unavailable", "This application cannot receive a vouch.", "This application cannot receive a vouch."],
  [400, "membership_request_expired", "This membership application has expired.", "This membership application has expired."],
  [400, "membership_voucher_tenure", "You have not reached the minimum voucher tenure.", "You have not reached the minimum voucher tenure."],
  [400, "membership_voucher_limit", "You have reached the pending-applicant vouch limit.", "You have reached the pending-applicant vouch limit."],
  [400, "membership_vouch_exists", "You have already vouched for this application.", "You have already vouched for this application."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [404, "feature_disabled", "Vouching is turned off for this makerspace.", "Vouching is turned off for this makerspace."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("shows vouch refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberVouch makerspaceId={7} />);
  const submit = screen.getByRole("button", { name: "Find applicant" });
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Vouch code"), { target: { value: "ABCD2345" } });
  fireEvent.click(submit);
  await expectRefusal(client, status, code, copy);
  expect(request).toHaveBeenCalledExactlyOnceWith(vouchPath, { method: "POST" });
});

it("records one vouch while pending and refreshes the membership cache", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockResolvedValueOnce({ display_name: "Ada", applied_at: "2026-10-10T12:00:00Z" })
    .mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberVouch makerspaceId={7} />);
  fireEvent.change(screen.getByLabelText("Vouch code"), { target: { value: "ABCD2345" } });
  fireEvent.click(screen.getByRole("button", { name: "Find applicant" }));
  const submit = await screen.findByRole("button", { name: "Record my vouch" });
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.submit(submit.closest("form")!);
  expect(request).toHaveBeenCalledTimes(2);
  expect(request).toHaveBeenLastCalledWith(vouchPath, { method: "POST", body: JSON.stringify({ confirm: true }) });
  finish({ id: 21, state: "awaiting_vouches" });
  expect(await screen.findByText("Your vouch is recorded.")).toBeVisible();
  expect(client.getQueryState(key)?.isInvalidated).toBe(true);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
] as const)("explains application export refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "revoked" }} />);
  fireEvent.click(screen.getByRole("button", { name: "Download application data" }));
  await expectRefusal(client, status, code, copy);
  expect(request).toHaveBeenCalledExactlyOnceWith("/member/makerspaces/7/admission/export");
});

it("offers Retry for an application cancellation outage and asks again before posting", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, {
    code: "tenant_migration_gate_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce({ id: 21, state: "canceled" });
  const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "awaiting_payment" }} />);
  fireEvent.click(openCancel().getByRole("button", { name: "Cancel application" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(cancelPath, { method: "POST" });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel application" }));
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
  expect(request.mock.calls).toEqual([[cancelPath, { method: "POST" }], [cancelPath, { method: "POST" }]]);
});
