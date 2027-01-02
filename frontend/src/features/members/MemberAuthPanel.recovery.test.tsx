import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../lib/api/errors";
import { MemberAuthPanel } from "./MemberAuthPanel";

// UIUX-AUDIT-1.0.0 (UX-A): there was no way from sign-in to password recovery, and pressing Enter in
// the Email field on a space without password sign-in sent an empty password to /auth/login.
const { publicV1Request, staffRequest } = vi.hoisted(() => ({ publicV1Request: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request, staffRequest, setAccessToken: vi.fn(), API_V1_URL: "/api/v1" }));
vi.mock("../auth/SocialSignInButtons", () => ({ SocialSignInButtons: () => null }));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemberAuthPanel onAuthenticated={vi.fn()} /></QueryClientProvider>);

describe("MemberAuthPanel recovery entry", () => {
  beforeEach(() => { publicV1Request.mockReset(); staffRequest.mockReset(); });

  it("offers Forgot password? on password sign-in, and recovery returns to this page (screens-08-r2 F2)", async () => {
    window.history.replaceState(null, "", "/m/lab/admin?section=events");
    publicV1Request.mockResolvedValue({});
    mount();
    expect(await screen.findByRole("link", { name: "Forgot password?" })).toHaveAttribute("href", "/reset-password?return=%2Fm%2Flab%2Fadmin%3Fsection%3Devents");
    window.history.replaceState(null, "", "/");
  });

  it("hides recovery and never submits a password sign-in when the space has none", async () => {
    publicV1Request.mockImplementation(async (path: string) => path === "/config" ? { password_login: { enabled: false } } : {});
    mount();
    await waitFor(() => expect(screen.queryByLabelText("Password")).toBeNull());
    expect(screen.queryByRole("link", { name: "Forgot password?" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.test" } });
    fireEvent.submit(screen.getByLabelText("Email").closest("form")!);
    expect(publicV1Request).not.toHaveBeenCalledWith("/auth/login", expect.anything());
  });

  it("shows the person check when resending the verification code asks for it", async () => {
    // The deployment has Turnstile keys (`/config` names the site key), as it must for the server to ask for the check.
    publicV1Request.mockImplementation(async (path: string) => path === "/auth/login" ? { access: "a", surface: "verification_only" }
      : path === "/config" ? { turnstile_site_key: "k" } : {});
    staffRequest.mockRejectedValueOnce(apiError(400, { code: "captcha_required", detail: "Captcha required.", turnstile_site_key: "k", turnstile_action: "code" }));
    mount();
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "member@example.test" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret-pass-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    fireEvent.click(await screen.findByRole("button", { name: "Resend code" }));
    expect(await screen.findByRole("group", { name: "Confirm you're a person" })).toBeInTheDocument();
    expect(screen.queryByText("Captcha required.")).toBeNull();
  });
});
