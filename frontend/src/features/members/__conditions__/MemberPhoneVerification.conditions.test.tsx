import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberPhoneVerification } from "../MemberPhoneVerification";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const start = "/auth/phone/link/start";
const confirm = "/auth/phone/link/confirm";
const phone = "+12025550100";

function enterPhone() {
  const input = screen.getByLabelText("Phone number");
  fireEvent.change(input, { target: { value: phone } });
  fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));
  return input;
}

it("sends one code, verifies that number and refreshes notification channels", async () => {
  let finish!: (value: { detail: string }) => void;
  request.mockImplementation(async path => path === start
    ? new Promise<{ detail: string }>(resolve => { finish = resolve; }) : { phone_e164: phone, verified: true });
  const client = show(<MemberPhoneVerification />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  expect(screen.queryByLabelText("Verification code")).toBeNull();
  const input = enterPhone();
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(input.closest("form")!);
  expect(request.mock.calls).toEqual([[start, { method: "POST", body: JSON.stringify({ phone }) }]]);
  finish({ detail: "Verification code sent." });
  fireEvent.change(await screen.findByLabelText("Verification code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify phone" }));
  expect(await screen.findByText("Phone verified. Choose your messaging consent next.")).toBeVisible();
  expect(request.mock.calls).toEqual([
    [start, { method: "POST", body: JSON.stringify({ phone }) }],
    [confirm, { method: "POST", body: JSON.stringify({ phone, code: "123456" }) }],
  ]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notify-contract"] });
  expect(screen.queryByLabelText("Verification code")).toBeNull();
});

it("takes a number typed with spaces and explains one without a country code (screens-05 F17)", async () => {
  request.mockResolvedValue({ detail: "Verification code sent." });
  show(<MemberPhoneVerification />);
  const input = screen.getByLabelText("Phone number"), send = screen.getByRole("button", { name: "Send verification code" });
  fireEvent.change(input, { target: { value: "98470 12345" } });
  fireEvent.click(send);
  expect(input).toHaveAccessibleDescription(expect.stringContaining("Start with + and your country code, then the number."));
  expect(request).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "+91 98470-12345" } });
  fireEvent.click(send);
  expect(await screen.findByText("Verification code sent.")).toBeVisible();
  expect(request).toHaveBeenCalledWith(start, { method: "POST", body: JSON.stringify({ phone: "+919847012345" }) });
});

it("places phone validation on the number and does not offer Retry", async () => {
  const detail = "Enter the number in full international format, starting with + and the country code (for example +14155552671).";
  request.mockRejectedValue(new StructuredApiError(400, { phone: [detail] }));
  show(<MemberPhoneVerification />);
  const input = enterPhone();
  expect(await screen.findByText(detail)).toBeVisible();
  expect(input).toHaveAccessibleDescription(expect.stringContaining(detail));
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("preserves the typed number when phone sign-in is unavailable", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { detail: "Phone sign-in is not available on this deployment." }));
  show(<MemberPhoneVerification />);
  const input = enterPhone();
  expect(await screen.findByText("Phone sign-in is not available on this deployment.")).toBeVisible();
  expect(input).toHaveValue(phone);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("offers Retry when the phone service is down", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Phone verification is unavailable." }))
    .mockResolvedValue({ detail: "Verification code sent." });
  show(<MemberPhoneVerification />);
  enterPhone();
  expect(await screen.findByText("Phone verification is unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Verification code sent.")).toBeVisible();
  expect(request.mock.calls).toEqual(Array.from({ length: 2 }, () => [start, { method: "POST", body: JSON.stringify({ phone }) }]));
});

it("keeps the entered code when the server rejects it", async () => {
  request.mockImplementation(async path => {
    if (path === start) return { detail: "Verification code sent." };
    throw new StructuredApiError(400, { detail: "Invalid or expired verification code." });
  });
  show(<MemberPhoneVerification />);
  enterPhone();
  const code = await screen.findByLabelText("Verification code");
  fireEvent.change(code, { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify phone" }));
  expect(await screen.findByText("Invalid or expired verification code.")).toBeVisible();
  expect(code).toHaveValue("123456");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenLastCalledWith(confirm, { method: "POST", body: JSON.stringify({ phone, code: "123456" }) });
});
