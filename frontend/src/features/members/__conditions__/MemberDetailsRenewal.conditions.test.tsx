import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberDetailsTask } from "../MemberDetailsTask";
import { MemberRenewalPanel } from "../MemberRenewalPanel";
import { detailsKey } from "../memberDetailsApi";
import { renewalKey, type RenewalStatus } from "../memberRenewalApi";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://example.test"); });

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));
const request = vi.mocked(memberRequest);
const schema = [{ id: "why", label: "Why join?", type: "short_text" as const, options: [], required: true }];
const details = { complete: false, blocking: true, missing: schema, application_schema: schema, answers: {} };
const renewal: RenewalStatus = {
  term_id: 5, plan_name: "Monthly", ends_at: "2026-12-01T00:00:00Z", target_plan_name: "Monthly", waiting_for: "you",
  asks_answers: true, asks_photo: false, application_schema: schema, payment_mode: "free", payment_instructions: "", renewal_payment_id: null,
};
const detailsPath = "/member/makerspaces/7/details";
const renewalPath = "/member/makerspaces/7/account/renewal";
const saveDetails = { method: "PUT", body: JSON.stringify({ answers: { why: "Robots" } }) };
const confirmDetails = { ...saveDetails, method: "POST" };
const canonical = "This item doesn't exist or you can't access it.";

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

beforeEach(() => { request.mockReset(); });

it("writes details once, updates the details cache and refreshes renewal", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const done = vi.fn();
  const client = show(<MemberDetailsTask makerspaceId={7} status={details} onDone={done} />);
  client.setQueryData(renewalKey(7), renewal);
  fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
  expect(await screen.findByRole("button", { name: "Saving…" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Complete your details" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(detailsPath, saveDetails);
  const next = { ...details, complete: true, missing: [], answers: { why: "Robots" } };
  finish(next);
  await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
  expect(client.getQueryData(detailsKey(7))).toEqual(next);
  expect(client.getQueryState(renewalKey(7))?.isInvalidated).toBe(true);
});

it.each([
  [403, "permission_denied", "An active member account is required.", "An active member account is required."],
  [404, "not_found", "Not found.", canonical],
  [404, "feature_disabled", "membership.member_answers is turned off for this makerspace.", "membership.member_answers is turned off for this makerspace."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
] as const)("keeps details on screen for %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberDetailsTask makerspaceId={7} status={details} />);
  fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.getByLabelText(/Why join/)).toHaveValue("Robots");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryData(detailsKey(7))).toBeUndefined();
});

it("links details validation to the answer and offers Retry only for the outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(400, { answers: { why: ["Use more detail."] } }))
    .mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }))
    .mockResolvedValue({ ...details, complete: true });
  const client = show(<MemberDetailsTask makerspaceId={7} status={details} />);
  fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
  await waitFor(() => expect(screen.getByLabelText(/Why join/)).toHaveAccessibleDescription("Use more detail."));
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll().at(-1)?.state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(client.getQueryData(detailsKey(7))).toMatchObject({ complete: true }));
  expect(request.mock.calls).toEqual(Array.from({ length: 3 }, () => [detailsPath, saveDetails]));
});

it("confirms renewal answers once and replaces the renewal cache", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation((path, options) => {
    expect(path).toBe(renewalPath);
    return options?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(renewal) as never;
  });
  const client = show(<MemberRenewalPanel makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Confirm your details to renew" }));
  expect(request.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([[renewalPath, confirmDetails]]);
  const next = { ...renewal, asks_answers: false, waiting_for: null };
  finish(next);
  await waitFor(() => expect(screen.queryByRole("form", { name: "Confirm your details to renew" })).toBeNull());
  expect(client.getQueryData(renewalKey(7))).toEqual(next);
});

it("sends consent and the staged photo key only after the renewal photo uploads", async () => {
  const file = new File(["photo"], "renewal.jpeg", { type: "image/jpeg" });
  const upload = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", upload);
  const next = { ...renewal, asks_answers: false, asks_photo: false, waiting_for: null };
  request.mockImplementation(async (path, options) => {
    if (path === renewalPath + "/photo") return { method: "PUT", url: "https://example.test/photo", object_key: "renewal/staged", content_type: file.type, headers: {} } as never;
    return (options?.method === "POST" ? next : { ...renewal, asks_answers: false, asks_photo: true }) as never;
  });
  try {
    const client = show(<MemberRenewalPanel makerspaceId={7} />);
    fireEvent.change(await screen.findByLabelText("Current photo"), { target: { files: [file] } });
    fireEvent.click(screen.getByRole("checkbox", { name: "I agree to this photo being stored for my membership." }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
    await waitFor(() => expect(client.getQueryData(renewalKey(7))).toEqual(next));
    expect(request.mock.calls).toEqual([
      [renewalPath], [renewalPath + "/photo", { method: "POST", body: JSON.stringify({ content_type: file.type, size: file.size }) }],
      [renewalPath, { method: "POST", body: JSON.stringify({ photo: { object_key: "renewal/staged", content_type: file.type, consent: true,
        consent_version: "2026-12", consent_locale: "en" } }) }],
    ]);
    expect(upload).toHaveBeenCalledExactlyOnceWith("https://example.test/photo", { method: "PUT", body: file, headers: {}, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
  } finally {
    vi.unstubAllGlobals();
  }
});

it.each([
  [400, "invalid", "You have already confirmed your details for this renewal.", "You have already confirmed your details for this renewal."],
  [400, "invalid", "Your plan does not ask you to confirm anything for renewal.", "Your plan does not ask you to confirm anything for renewal."],
  [400, "invalid", "There is no application on file to update.", "There is no application on file to update."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
] as const)("retains renewal answers for %s %s without Retry (%s)", async (status, code, detail, copy) => {
  request.mockImplementation(async (_path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(status, { code, detail });
    return renewal as never;
  });
  const client = show(<MemberRenewalPanel makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.getByLabelText(/Why join/)).toHaveValue("Robots");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryData(renewalKey(7))).toEqual(renewal);
});

it("offers Retry after a renewal read outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }))
    .mockResolvedValue(renewal);
  const client = show(<MemberRenewalPanel makerspaceId={7} />);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Service unavailable.")).toBeVisible();
  expect(client.getQueryState(renewalKey(7))?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("button", { name: "Confirm my details" })).toBeEnabled();
  expect(request.mock.calls).toEqual([[renewalPath], [renewalPath]]);
});

it("offers Retry on a renewal confirmation outage and keeps the answers", async () => {
  const write = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ ...renewal, asks_answers: false, waiting_for: null });
  request.mockImplementation((_path, options) => options?.method === "POST" ? write() : Promise.resolve(renewal) as never);
  const client = show(<MemberRenewalPanel makerspaceId={7} />);
  fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Robots" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  expect(screen.getByLabelText(/Why join/)).toHaveValue("Robots");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(client.getQueryData(renewalKey(7))).toMatchObject({ asks_answers: false }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[renewalPath, confirmDetails], [renewalPath, confirmDetails]]);
});
