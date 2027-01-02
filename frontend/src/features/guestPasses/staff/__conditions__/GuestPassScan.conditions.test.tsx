import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { GuestPassScan } from "../GuestPassScan";
import { useGuestPassScanIntercept } from "../useGuestPassScanIntercept";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const path = "/admin/makerspaces/3/guest-passes/scan";
const token = "gp1.42.signature";
const request = { method: "POST", body: JSON.stringify({ token }) };
const validPass = { valid: true, reason: "", pass_id: 42, holder_name: "Alex",
  kind: "day", valid_until: "2026-12-03T21:00:00Z", entitlements: { borrow: "on_site" } };

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const update = vi.spyOn(client, "setQueryData");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { invalidate, update };
}

function manualScan() {
  fireEvent.change(screen.getByLabelText("Pass code"), { target: { value: " " + token + " " } });
  fireEvent.click(screen.getByRole("button", { name: "Check pass" }));
}

it.each([
  ["revoked", "This pass was withdrawn."],
  ["off", "Guest passes are switched off in this space."],
  ["expired", "This pass has ended."],
  ["converted", "This guest has joined as a member."],
  ["not_yet_valid", "This pass hasn't started yet."],
  ["unavailable", "This pass isn't usable right now (for example, an unpaid day pass)."],
  ["unknown", "This code isn't a pass from this space."],
] as const)("shows a %s pass as invalid without changing cached data", async (reason, copy) => {
  vi.mocked(staffRequest).mockResolvedValue({
    ...validPass, valid: false, reason,
    ...(reason === "unknown" ? { pass_id: null, holder_name: "", kind: "", valid_until: null, entitlements: {} } : {}),
  });
  const { invalidate, update } = mount(<GuestPassScan makerspaceId={3} />);
  manualScan();
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.getByText("Not valid")).toBeVisible();
  expect(screen.queryByText("Valid pass")).not.toBeInTheDocument();
  if (reason === "unknown") expect(screen.queryByText("Alex")).not.toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
  expect(invalidate).not.toHaveBeenCalled();
  expect(update).not.toHaveBeenCalled();
});

it("sends exactly one read-only check while the manual scan is pending", async () => {
  let resolve: (value: typeof validPass) => void = () => { throw new Error("Scan has not started"); };
  vi.mocked(staffRequest).mockImplementation(() => new Promise((done) => { resolve = done; }));
  const { invalidate, update } = mount(<GuestPassScan makerspaceId={3} />);
  manualScan();
  const pending = await screen.findByRole("button", { name: "Checking…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
  resolve(validPass);
  expect(await screen.findByText("Valid pass")).toBeVisible();
  expect(invalidate).not.toHaveBeenCalled();
  expect(update).not.toHaveBeenCalled();
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "feature_disabled", "membership.guest_passes is turned off for this makerspace.", "membership.guest_passes is turned off for this makerspace."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [404, "not_found", "This item doesn't exist or you can't access it.", "Not found."],
] as const)("shows the %s %s manual scan refusal without Retry", async (status, code, copy, detail) => {
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount(<GuestPassScan makerspaceId={3} />);
  manualScan();
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
});

it("retries a manual scan outage with the original code", async () => {
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(503, {
    code: "service_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce(validPass);
  mount(<GuestPassScan makerspaceId={3} />);
  manualScan();
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Valid pass")).toBeVisible();
  expect(vi.mocked(staffRequest).mock.calls).toEqual([[path, request], [path, request]]);
});

function Intercept({ enabled = true, fallback }: { enabled?: boolean; fallback: (value: string) => void }) {
  const { intercept, panel } = useGuestPassScanIntercept({
    id: 3, enabled_modules: ["membership"], enabled_features: enabled ? ["membership.guest_passes"] : [],
  });
  function scan(value: string) {
    if (!intercept(value)) fallback(value);
  }
  return <>
    <button onClick={() => { scan(token); scan(token); }}>Scan guest QR twice</button>
    <button onClick={() => scan("inventory-code")}>Scan inventory QR</button>
    {panel}
  </>;
}

it("passes non-guest labels through and leaves guest tokens to the scanner when off", () => {
  const fallback = vi.fn();
  mount(<Intercept fallback={fallback} enabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Scan guest QR twice" }));
  fireEvent.click(screen.getByRole("button", { name: "Scan inventory QR" }));
  expect(fallback.mock.calls).toEqual([[token], [token], ["inventory-code"]]);
  expect(staffRequest).not.toHaveBeenCalled();
});

it("intercepts one guest check and clears the result when an inventory label arrives", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ ...validPass, valid: false, reason: "revoked" });
  const fallback = vi.fn();
  const { invalidate } = mount(<Intercept fallback={fallback} />);
  fireEvent.click(screen.getByRole("button", { name: "Scan guest QR twice" }));
  expect(await screen.findByText("This pass was withdrawn.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
  expect(fallback).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Scan inventory QR" }));
  expect(fallback).toHaveBeenCalledExactlyOnceWith("inventory-code");
  await waitFor(() => expect(screen.queryByText("This pass was withdrawn.")).not.toBeInTheDocument());
  expect(invalidate).not.toHaveBeenCalled();
});

it("keeps a concealed scan refusal private, then retries a transient failure only", async () => {
  const concealed = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(staffRequest).mockRejectedValueOnce(concealed)
    .mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce(validPass);
  mount(<Intercept fallback={vi.fn()} />);
  const scanner = screen.getByRole("button", { name: "Scan guest QR twice" });
  fireEvent.click(scanner);
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(concealed).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  fireEvent.click(scanner);
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Valid pass")).toBeVisible();
  expect(vi.mocked(staffRequest).mock.calls).toEqual([[path, request], [path, request], [path, request]]);
});

it("checks the same still-valid pass again after the first read settles", async () => {
  vi.mocked(staffRequest).mockResolvedValue(validPass);
  const { invalidate, update } = mount(<GuestPassScan makerspaceId={3} />);
  manualScan();
  expect(await screen.findByText("Valid pass")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Check pass" }));
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls).toEqual([[path, request], [path, request]]));
  expect(await screen.findByText("Valid pass")).toBeVisible();
  expect(screen.queryByText("Not valid")).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(update).not.toHaveBeenCalled();
});
