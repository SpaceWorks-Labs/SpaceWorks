import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PhoneSignInStep } from "./PhoneSignInStep";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request }));

function mount(props: Partial<ComponentProps<typeof PhoneSignInStep>> = {}) {
  const handlers = { onSignedIn: vi.fn(), onMfaChallenge: vi.fn(), onBack: vi.fn() };
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <PhoneSignInStep {...handlers} {...props} />
  </QueryClientProvider>);
  return handlers;
}

async function sendCode() {
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  await screen.findByLabelText("Sign-in code");
}

describe("PhoneSignInStep", () => {
  beforeEach(() => { publicV1Request.mockReset(); });

  it("keeps Send code disabled until a number is entered", () => {
    mount();
    expect(screen.getByRole("button", { name: "Send code" })).toHaveAttribute("aria-disabled", "true");
    expect(publicV1Request).not.toHaveBeenCalled();
  });

  it("sends the code, then signs in with the number and code", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: "If that number is registered, a code is on its way." })
      .mockResolvedValueOnce({ access: "token", surface: "member" });
    const { onSignedIn } = mount();
    await sendCode();
    expect(publicV1Request).toHaveBeenCalledWith("/auth/phone/login/start", expect.objectContaining({ method: "POST", body: JSON.stringify({ phone: "+447700900123" }) }));
    expect(screen.getByText(/a code is on its way/)).toHaveAttribute("role", "status");
    // Resend is locked by the cooldown right after a send.
    expect(screen.getByRole("button", { name: /Send a new code in \d+ seconds?/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Sign-in code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledWith({ access: "token", surface: "member" }));
    expect(publicV1Request).toHaveBeenLastCalledWith("/auth/phone/login/confirm", expect.objectContaining({ body: JSON.stringify({ phone: "+447700900123", code: "123456" }) }));
  });

  it("hands an MFA challenge to the host instead of signing in", async () => {
    const challenge = { mfa_required: true, challenge: "abc", factors: ["totp"] };
    publicV1Request.mockResolvedValueOnce({ detail: "ok" }).mockResolvedValueOnce(challenge);
    const { onMfaChallenge, onSignedIn } = mount();
    await sendCode();
    fireEvent.change(screen.getByLabelText("Sign-in code"), { target: { value: "654321" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(onMfaChallenge).toHaveBeenCalledWith(challenge));
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("shows the server's typed error for a wrong code", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: "ok" })
      .mockRejectedValueOnce(new StructuredApiError(400, { detail: "Invalid or expired code." }));
    const { onSignedIn } = mount();
    await sendCode();
    fireEvent.change(screen.getByLabelText("Sign-in code"), { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid or expired code.");
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("explains an unconfigured deployment when the start route answers 404", async () => {
    publicV1Request.mockRejectedValueOnce(new StructuredApiError(404, { detail: "Phone sign-in is not configured." }));
    mount();
    fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
    fireEvent.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Phone sign-in is not configured.");
  });

  it("goes back to the other sign-in methods", () => {
    const { onBack } = mount();
    fireEvent.click(screen.getByRole("button", { name: "Use another sign-in method" }));
    expect(onBack).toHaveBeenCalledOnce();
  });
});
