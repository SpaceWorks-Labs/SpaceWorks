import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest, staffRequest } from "../../../lib/api";
import { MemberEventCancel } from "../MemberEventCancel";
import { MemberEventFeedback } from "../MemberEventFeedback";
import { PartnerEvents } from "../PartnerEvents";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));
const member = vi.mocked(memberRequest);
const staff = vi.mocked(staffRequest);
const base = "/member/makerspaces/7";
const activity = ["member", "forge", "activity"];
const partnerKey = ["member", "forge", "partner-events"];
const cancelPath = base + "/event-registrations/11/cancel/";
const feedbackPath = base + "/event-registrations/11/feedback/";
const certificatePath = base + "/event-certificates/9/download/";
const partnerList = base + "/collaborative-events/";
const partnerPath = partnerList + "4/register/";
const moduleOff = "events is turned off for this makerspace.";
const canonical = "This item doesn't exist or you can't access it.";
const membership = "This needs an active membership of this space. Join or renew from your member area, or ask space staff if you think your membership should be active.";
const partner = { id: 4, title: "Partner workshop", starts_at: "2026-11-01T10:00:00Z", host_name: "Host", host_slug: "host",
  registration_open: true, registration_requires_approval: false, series: null, host_waiver: null };
const feedbackForm = { survey: { title: "Workshop feedback", questions: [{ id: "notes", type: "short_text", label: "Notes", required: true, options: [] }] },
  requires_auth: true, certificate: null };

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(activity, {});
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

beforeEach(() => { member.mockReset(); staff.mockReset(); });

async function refuse(client: QueryClient, status: number, code: string, copy: string) {
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryState(activity)?.isInvalidated).toBe(false);
}

const cancellation = <MemberEventCancel makerspaceId={7} makerspaceSlug="forge" registrationId={11} status="registered" />;
function cancelRegistration() {
  fireEvent.click(screen.getByRole("button", { name: "Cancel registration" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, cancel it" }));
}

it.each([
  [403, "membership_required", "An active membership is required.", "An active membership is required."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [409, "invalid_transition", "This registration cannot be cancelled.", "This registration cannot be cancelled."],
  [409, "invalid_transition", "The member cancellation deadline has passed.", "The member cancellation deadline has passed."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("shows event cancellation refusal %s %s without Retry", async (status, code, detail, copy) => {
  staff.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(cancellation);
  cancelRegistration();
  await refuse(client, status, code, copy);
  expect(staff).toHaveBeenCalledExactlyOnceWith(cancelPath, { method: "POST", body: "{}" });
});

it("offers Retry after an event cancellation outage and confirms again", async () => {
  staff.mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ status: "cancelled" });
  const client = show(cancellation);
  cancelRegistration();
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  expect(staff).toHaveBeenCalledExactlyOnceWith(cancelPath, { method: "POST", body: "{}" });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, cancel it" }));
  expect(await screen.findByRole("button", { name: "Registration cancelled" })).toBeDisabled();
  expect(staff).toHaveBeenNthCalledWith(2, cancelPath, { method: "POST", body: "{}" });
});

const feedback = <MemberEventFeedback makerspaceId={7} makerspaceSlug="forge" registrationId={11} feedbackPath={feedbackPath} certificate={null} />;
const feedbackPost = { method: "POST", body: JSON.stringify({ answers: { notes: "More benches" }, email: "sam@example.test" }) };

async function openFeedback() {
  fireEvent.click(screen.getByRole("button", { name: "Leave feedback" }));
  const notes = await screen.findByLabelText(/Notes/);
  fireEvent.change(notes, { target: { value: "More benches" } });
  fireEvent.change(screen.getByLabelText("Registration email"), { target: { value: "sam@example.test" } });
  return screen.getByRole("button", { name: "Submit feedback" });
}

it("validates feedback, posts it once, and refreshes member data and the form", async () => {
  let finish: (value: unknown) => void = () => undefined;
  member.mockImplementation((path, init) => {
    expect(path).toBe(feedbackPath);
    return init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(feedbackForm) as never;
  });
  const client = show(feedback);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  fireEvent.click(screen.getByRole("button", { name: "Leave feedback" }));
  const formSubmit = await screen.findByRole("button", { name: "Submit feedback" });
  fireEvent.submit(formSubmit.closest("form")!);
  expect(await screen.findByText("This question is required.")).toBeVisible();
  expect(member).toHaveBeenCalledExactlyOnceWith(feedbackPath);
  fireEvent.change(screen.getByLabelText(/Notes/), { target: { value: "More benches" } });
  fireEvent.change(screen.getByLabelText("Registration email"), { target: { value: "sam@example.test" } });
  fireEvent.click(formSubmit);
  const busy = await screen.findByRole("button", { name: "Submitting…" });
  expect(busy).toBeDisabled();
  fireEvent.submit(busy.closest("form")!);
  expect(member.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[feedbackPath, feedbackPost]]);
  finish({ thank_you_text: "Thank you." });
  expect(await screen.findByText("Feedback recorded.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member"] });
  expect(member.mock.calls.filter(([, init]) => !init).length).toBeGreaterThan(1);
});

it.each([
  [403, "membership_required", "An active membership is required.", "An active membership is required."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [404, "feedback_not_found", "Feedback eligibility could not be verified.", "Feedback eligibility could not be verified."],
  [409, "feedback_conflict", "Feedback was already submitted with different answers.", "Feedback was already submitted with different answers."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("keeps feedback on screen for %s %s without Retry", async (status, code, detail, copy) => {
  member.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(status, { code, detail });
    return feedbackForm as never;
  });
  const client = show(feedback);
  fireEvent.click(await openFeedback());
  await refuse(client, status, code, copy);
  expect(screen.getByLabelText(/Notes/)).toHaveValue("More benches");
});

const certificate = (status: string) => <MemberEventFeedback makerspaceId={7} makerspaceSlug="forge" registrationId={11}
  feedbackPath={null} certificate={{ id: 9, status, revision: 1 }} />;

it.each([
  [404, "not_found", "Not found.", canonical],
  [410, "certificate_revoked", "Certificate revoked.", "Certificate revoked."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("explains certificate download refusal %s %s without Retry", async (status, code, detail, copy) => {
  member.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(certificate("active"));
  fireEvent.click(screen.getByRole("button", { name: "Download certificate" }));
  await refuse(client, status, code, copy);
  expect(member).toHaveBeenCalledExactlyOnceWith(certificatePath);
});

it("offers Retry after a certificate storage outage and refreshes activity on download", async () => {
  member.mockRejectedValueOnce(new StructuredApiError(503, { code: "storage_unavailable", detail: "Certificate storage is unavailable." }))
    .mockResolvedValueOnce({ url: "#downloaded" });
  const client = show(certificate("active"));
  fireEvent.click(screen.getByRole("button", { name: "Download certificate" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Certificate storage is unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  try {
    fireEvent.click(retry);
    await waitFor(() => expect(window.location.hash).toBe("#downloaded"));
    expect(member.mock.calls).toEqual([[certificatePath], [certificatePath]]);
    expect(client.getQueryState(activity)?.isInvalidated).toBe(true);
  } finally {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
});

it("shows a revoked certificate without a download action", () => {
  show(certificate("revoked"));
  expect(screen.getByText("This certificate was withdrawn.")).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
  expect(member).not.toHaveBeenCalled();
});

const partnerView = <PartnerEvents makerspaceId={7} slug="forge" />;
const partnerPost = { method: "POST", body: JSON.stringify({ custom_answers: {}, host_waiver_accepted: false }) };

it("registers at a partner once and refreshes activity and partner availability", async () => {
  let finish: (value: unknown) => void = () => undefined;
  staff.mockImplementation((path, init) => {
    if (path === partnerPath && init?.method === "POST") return new Promise(resolve => { finish = resolve; });
    expect(path).toBe(partnerList);
    return Promise.resolve([partner]) as never;
  });
  const client = show(partnerView);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const submit = await screen.findByRole("button", { name: "Register" });
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.click(submit);
  expect(staff.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[partnerPath, partnerPost]]);
  finish({ status: "registered" });
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: activity }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: partnerKey });
});

it.each([
  [403, "membership_required", "Membership required.", membership],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [409, "registration_closed", "Registration for this event is closed.", "Registration for this event is closed."],
  [409, "registration_rejected", "This registration application was rejected.", "This registration application was rejected."],
  [403, "waiver_acceptance_required", "Accept the current makerspace waiver first.", "Accept the space's current waiver in your member area, then try again."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("explains partner registration refusal %s %s without Retry", async (status, code, detail, copy) => {
  staff.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(status, { code, detail });
    return [partner] as never;
  });
  const client = show(partnerView);
  fireEvent.click(await screen.findByRole("button", { name: "Register" }));
  await refuse(client, status, code, copy);
  expect(staff.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[partnerPath, partnerPost]]);
});

it("offers Retry after a partner registration outage", async () => {
  const write = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ status: "registered" });
  staff.mockImplementation((_path, init) => init?.method === "POST" ? write() : Promise.resolve([partner]) as never);
  const client = show(partnerView);
  fireEvent.click(await screen.findByRole("button", { name: "Register" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(client.getQueryState(activity)?.isInvalidated).toBe(true));
  expect(staff.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[partnerPath, partnerPost], [partnerPath, partnerPost]]);
});

it("places a server feedback email error on the input", async () => {
  member.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(400, { email: ["Enter a valid email address."] });
    return feedbackForm as never;
  });
  const client = show(feedback);
  fireEvent.click(await openFeedback());
  await waitFor(() => expect(screen.getByLabelText("Registration email")).toHaveAccessibleDescription("Enter a valid email address."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("retries a feedback outage with the same answers and email", async () => {
  const write = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, {
    code: "tenant_migration_gate_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce({ thank_you_text: "Thank you." });
  member.mockImplementation((_path, init) => init?.method === "POST" ? write() : Promise.resolve(feedbackForm) as never);
  const client = show(feedback);
  fireEvent.click(await openFeedback());
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Feedback recorded.")).toBeVisible();
  expect(member.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[feedbackPath, feedbackPost], [feedbackPath, feedbackPost]]);
});

it("keeps the partner contact error on its field and avoids another registration", async () => {
  staff.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(400, { email: ["Enter a contact email."] });
    return [partner] as never;
  });
  const client = show(partnerView);
  fireEvent.click(await screen.findByRole("button", { name: "Register" }));
  const email = await screen.findByLabelText("Contact email");
  expect(email).toHaveAccessibleDescription("The event needs a contact address because your account has none. Enter a contact email.");
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(staff.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[partnerPath, partnerPost]]);
});
