import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { AccountRestorePage } from "./AccountRestorePage";
import { providerOptions, readSocialRestoreReturn } from "./AccountRestoreSocial";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", () => ({ publicV1Request }));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><AccountRestorePage /></QueryClientProvider>);
const go = (url: string) => window.history.pushState(null, "", url);

beforeEach(() => { publicV1Request.mockReset(); sessionStorage.clear(); go("/account/restore"); });
afterEach(() => go("/"));

describe("restore by phone", () => {
  it("sends a code, then restores with the code and a new password", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: "ok" }).mockResolvedValueOnce({ restored: true, detail: "Your account is restored." });
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "Phone" }));
    const send = screen.getByRole("button", { name: "Send code" });
    expect(send).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
    fireEvent.click(send);
    fireEvent.change(await screen.findByLabelText("Six-digit code"), { target: { value: "123456" } });
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a-long-new-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore account" }));
    expect(await screen.findByText("Your account is restored.")).toBeVisible();
    expect(publicV1Request).toHaveBeenLastCalledWith("/auth/account/restore/phone", expect.objectContaining({
      body: JSON.stringify({ phone: "+447700900123", code: "123456", new_password: "a-long-new-password" }) }));
  });

  it("shows the typed refusal when the code is rejected", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: "ok" }).mockRejectedValueOnce(new StructuredApiError(400, { detail: "Invalid or expired code." }));
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "Phone" }));
    fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
    fireEvent.click(screen.getByRole("button", { name: "Send code" }));
    fireEvent.change(await screen.findByLabelText("Six-digit code"), { target: { value: "000000" } });
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "pw-for-restore" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid or expired code.");
  });
});

describe("restore by provider", () => {
  it("lists only providers that can prove fresh sign-in and redirects after start", async () => {
    publicV1Request.mockImplementation((path: string) => Promise.resolve(path === "/config"
      ? { social_auth: { github: true, google: { enabled: true, web_client_id: "g" } } }
      : { authorization_url: "https://idp.example.test/authorize", state: "s", nonce: "n1", expires_in: 300 }));
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign, origin: window.location.origin, search: "", hash: "", pathname: "/account/restore" });
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "Provider" }));
    await screen.findByRole("option", { name: "Google" });
    expect(screen.queryByRole("option", { name: /GitHub/ })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "maker" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue to provider" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://idp.example.test/authorize"));
    expect(sessionStorage.getItem("spaceworks.restore.social.nonce")).toBe("n1");
    vi.unstubAllGlobals();
  });

  // line-web-01-r2 F8: only an https provider address is followed; anything else shows the translated refusal.
  it.each(["javascript:alert(1)", "http://idp.example.test/authorize"])("F8 never navigates to %s", async unsafe => {
    publicV1Request.mockImplementation((path: string) => Promise.resolve(path === "/config"
      ? { social_auth: { google: { enabled: true, web_client_id: "g" } } }
      : { authorization_url: unsafe, state: "s", nonce: "n1", expires_in: 300 }));
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign, origin: window.location.origin, search: "", hash: "", pathname: "/account/restore" });
    try {
      mount();
      fireEvent.click(screen.getByRole("radio", { name: "Provider" }));
      await screen.findByRole("option", { name: "Google" });
      fireEvent.change(screen.getByLabelText("Username"), { target: { value: "maker" } });
      fireEvent.click(screen.getByRole("button", { name: "Continue to provider" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("The sign-in address is invalid.");
      expect(assign).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("is disabled with an explanation when no provider can restore", async () => {
    publicV1Request.mockResolvedValue({ social_auth: { github: true } });
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "Provider" }));
    expect(await screen.findByText("No provider can restore an account on this deployment.")).toBeVisible();
    // The explanation is shown once, by the blocked action, and is its description.
    expect(screen.getAllByText("No provider can restore an account on this deployment.")).toHaveLength(1);
    const next = screen.getByRole("button", { name: "Continue to provider" });
    expect(next).toHaveAttribute("aria-disabled", "true");
    expect(next).toHaveAccessibleDescription("No provider can restore an account on this deployment.");
  });

  it("completes the restore when the provider returns with a code", async () => {
    sessionStorage.setItem("spaceworks.restore.social.nonce", "n1");
    go("/account/restore?state=raw-state&code=auth-code");
    publicV1Request.mockImplementation((path: string) => Promise.resolve(path === "/config" ? {} : { restored: true, detail: "Your account is restored." }));
    mount();
    expect(await screen.findByText("Your account is restored.")).toBeVisible();
    expect(publicV1Request).toHaveBeenCalledWith("/auth/account/restore/social/complete", expect.objectContaining({
      body: JSON.stringify({ state: "raw-state", nonce: "n1", code: "auth-code" }) }));
  });

  it("shows the typed error when the provider proof is refused", async () => {
    sessionStorage.setItem("spaceworks.restore.social.nonce", "n1");
    go("/account/restore#state=raw-state&id_token=tok");
    publicV1Request.mockImplementation((path: string) => path === "/config" ? Promise.resolve({})
      : Promise.reject(new StructuredApiError(401, { detail: "Invalid or expired restore proof." })));
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid or expired restore proof.");
    // Not a dead end: start again shows the username form.
    fireEvent.click(screen.getByRole("button", { name: "Start again" }));
    expect(await screen.findByLabelText("Username")).toBeVisible();
    expect(screen.getByRole("link", { name: "Return to sign-in" })).toHaveAttribute("href", "/member");
  });
});

describe("helpers", () => {
  it("reads code and id_token returns but never mistakes the emailed link for one", () => {
    expect(readSocialRestoreReturn("?state=a&code=b", "")).toEqual({ state: "a", code: "b", idToken: "" });
    expect(readSocialRestoreReturn("", "#state=a&id_token=t")).toEqual({ state: "a", code: "", idToken: "t" });
    expect(readSocialRestoreReturn("", "#email=a%40b.c&token=x&state=zzz").state).toBe("");
  });
  it("offers Google, Apple and OIDC but never GitHub", () => {
    expect(providerOptions({ github: true, google: { enabled: true, web_client_id: "g" }, apple: { enabled: false, service_id: "a" },
      "oidc:acme": { enabled: true, display_name: "Acme", client_id: "c", issuer: "i" } })).toEqual([
      { value: "google", label: "Google" }, { value: "oidc:acme", label: "Acme" }]);
  });
});

describe("restore by email link", () => {
  it("still restores with the emailed proof", async () => {
    go("/account/restore#email=a%40b.c&token=tok");
    publicV1Request.mockResolvedValue({ restored: true, detail: "Your account is restored." });
    mount();
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "new-password-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore account" }));
    expect(await screen.findByText("Your account is restored.")).toBeVisible();
  });
});
