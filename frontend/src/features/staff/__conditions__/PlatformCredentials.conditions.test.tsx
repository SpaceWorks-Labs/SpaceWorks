import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { PlatformSocialAuthPanel } from "../PlatformSocialAuthPanel";
import { PlatformStripeConnectPanel } from "../PlatformStripeConnectPanel";
import { SecuritySettingsPanel } from "../SecuritySettingsPanel";
import type { Makerspace } from "../panels/shared";

// UI-GAP-PLAT: the platform credential screens (social sign-in, Stripe Connect) and one space's security settings.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("../../../lib/api/requests", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

type Reply = (path: string, init?: RequestInit) => unknown;
function show(ui: ReactElement, reply: Reply) {
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    const out = reply(path, init);
    return out instanceof Error ? Promise.reject(out) : Promise.resolve(out);
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={["/m/lab/admin/security"]}>{ui}</MemoryRouter></QueryClientProvider>);
  return invalidate;
}
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const isField = (el: HTMLElement) => /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
const fieldNow = (name: string | RegExp) => screen.getAllByLabelText(name).find(isField)!;
const field = async (name: string | RegExp) => (await screen.findAllByLabelText(name)).find(isField)!;
beforeEach(() => { api.staffRequest.mockReset(); });

const social = (over: object = {}) => ({ google_enabled: true, apple_enabled: true, github_enabled: true, google_web_client_id: "", google_ios_client_id: "",
  google_android_client_id: "", apple_service_id: "", apple_native_app_ids: [], apple_team_id: "", apple_key_id: "", apple_private_key_set: false,
  github_client_id: "", github_client_secret_set: false, ...over });
const socialPanel = (read: object, mutate: Reply = () => social()) =>
  show(<PlatformSocialAuthPanel />, (path, init) => init?.method ? mutate(path, init) : read);

describe("social sign-in settings by installed provider", () => {
  it("only the providers this deployment installed show their fields, and the missing ones are named", async () => {
    socialPanel(social({ apple_enabled: false, github_enabled: false }));
    expect(await field("Web client ID")).toBeVisible();
    expect(screen.queryByLabelText("Web Service ID")).toBeNull();
    expect(screen.queryByLabelText("GitHub client ID")).toBeNull();
  });
  it("with no provider installed the page says so and offers no field", async () => {
    socialPanel(social({ google_enabled: false, apple_enabled: false, github_enabled: false }));
    expect(await screen.findByText("No social sign-in provider was installed on this deployment.")).toBeVisible();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
  it("a saved GitHub secret is never shown; a blank replacement is not sent", async () => {
    socialPanel(social({ github_client_id: "gh-1", github_client_secret_set: true }));
    const secret = await field("GitHub client secret");
    expect(secret).toHaveValue("");
    expect(secret).toHaveAttribute("placeholder", "Secret set — leave blank to keep it");
    fireEvent.change(fieldNow("GitHub client ID"), { target: { value: "gh-2" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    const body = JSON.parse(writes()[0][1].body);
    expect(body.github_client_id).toBe("gh-2");
    expect(body).not.toHaveProperty("github_client_secret");
  });
  it("clearing the saved GitHub secret disables the secret field", async () => {
    socialPanel(social({ github_client_secret_set: true }));
    fireEvent.click(await field("Clear saved GitHub secret"));
    expect(fieldNow("GitHub client secret")).toBeDisabled();
  });
  it("a 400 puts each message under its own field and keeps what was typed", async () => {
    socialPanel(social(), () => new StructuredApiError(400, { github_client_id: ["Enter the client ID from your GitHub OAuth App."] }));
    const id = await field("GitHub client ID");
    fireEvent.change(id, { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByText("Enter the client ID from your GitHub OAuth App.")).toBeVisible();
    expect(id).toHaveAttribute("aria-invalid", "true");
    expect(id).toHaveValue("nope");
  });
  it("a refusal that names no field shows the server's sentence in an alert", async () => {
    socialPanel(social(), () => new StructuredApiError(403, { detail: "Only a platform superadmin can change social sign-in.", code: "forbidden" }));
    fireEvent.change(await field("GitHub client ID"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a platform superadmin can change social sign-in.");
  });
  it("a second Save while the first is in flight sends one PATCH, then reloads the settings", async () => {
    let finish: (value: unknown) => void = () => undefined;
    const invalidate = socialPanel(social());
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
      init?.method ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(social()));
    fireEvent.change(await field("GitHub client ID"), { target: { value: "gh" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(fieldNow("GitHub client ID")).toBeDisabled();
    finish(social());
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-social-auth"] }));
    expect(writes()).toHaveLength(1);
  });
});

const stripe = (over: object = {}) => ({ id: 1, stripe_publishable_key_set: true, stripe_secret_key_set: true, stripe_webhook_secret_set: true,
  stripe_connect_client_id: "ca_123", application_fee_bps: 50, updated_at: "2026-11-01T00:00:00Z", ...over });
const stripePanel = (read: object, mutate: Reply = () => stripe()) =>
  show(<PlatformStripeConnectPanel />, (path, init) => init?.method ? mutate(path, init) : read);

describe("Stripe Connect settings by credential state", () => {
  it("fully configured reads Connect credentials configured, shows no secret and enables every Clear", async () => {
    stripePanel(stripe());
    expect(await screen.findByText("Connect credentials configured")).toBeVisible();
    expect(fieldNow("Platform secret key")).toHaveValue("");
    for (const name of ["Clear publishable key", "Clear secret key", "Clear webhook secret"]) {
      const clear = screen.getByRole("button", { name: new RegExp("^" + name) });
      expect(clear).toBeEnabled();
      expect(clear).not.toHaveAttribute("aria-disabled");
    }
  });
  it("nothing saved reads Not configured and disables every Clear with its reason", async () => {
    stripePanel(stripe({ stripe_publishable_key_set: false, stripe_secret_key_set: false, stripe_webhook_secret_set: false, stripe_connect_client_id: "" }));
    expect(await screen.findByText("Not configured")).toBeVisible();
    // Blocked with its reason: focusable (aria-disabled), described by the reason, and a click opens no confirmation.
    const clear = screen.getByRole("button", { name: /^Clear secret key/ });
    expect(clear).toHaveAttribute("aria-disabled", "true");
    expect(clear).toHaveAccessibleDescription(/.+/);
    fireEvent.click(clear);
    expect(screen.queryByText("Connected payment services using this credential may stop working.")).not.toBeInTheDocument();
  });
  it("clearing a credential confirms first, says services may stop, then sends only that field empty", async () => {
    const invalidate = stripePanel(stripe());
    fireEvent.click(await screen.findByRole("button", { name: /^Clear webhook secret/ }));
    expect(screen.getByText("Connected payment services using this credential may stop working.")).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /^Clear credential/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toEqual({ stripe_webhook_secret: "" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-payment-settings"] }));
  });
  it("a typed key is sent once and the field empties; an untouched key is not sent", async () => {
    stripePanel(stripe());
    const secret = await field("Platform secret key");
    fireEvent.change(secret, { target: { value: "sk_live_x" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toEqual({ stripe_connect_client_id: "ca_123", application_fee_bps: 50, stripe_secret_key: "sk_live_x" });
    await waitFor(() => expect(secret).toHaveValue(""));
  });
  it("a refused save shows the server's sentence in an alert and keeps the typed key", async () => {
    stripePanel(stripe(), () => new StructuredApiError(403, { detail: "Only a platform superadmin can change payment credentials.", code: "forbidden" }));
    const secret = await field("Platform secret key");
    fireEvent.change(secret, { target: { value: "sk_bad" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a platform superadmin can change payment credentials.");
    expect(secret).toHaveValue("sk_bad");
  });
  it("a second Save while the first is in flight sends one PATCH", async () => {
    let finish: (value: unknown) => void = () => undefined;
    stripePanel(stripe());
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
      init?.method ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(stripe()));
    fireEvent.change(await field("Platform secret key"), { target: { value: "sk" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled();
    expect(writes()).toHaveLength(1);
    finish(stripe());
  });
});

const KEY = "security.passkeys_allowed";
const setting = (value: boolean, lock: object | null = null) => ({ key: KEY, label: "Allow passkeys", description: "Staff may use a passkey.", kind: "bool",
  default: true, choices: [], value, strict_value: false, lock });
const security = (over: object = {}) => ({ makerspace_id: 7, settings: [setting(true)], can_edit: true, can_lock: false, edited_as: "space", ...over });
const pii = { makerspace_id: 7, viewer_is_superadmin: false, pii_visible: true, active: null, space_grants: [], recent: [] };
const securityPanel = (read: object, mutate: Reply = () => security()) =>
  show(<SecuritySettingsPanel makerspace={{ id: 7, name: "Lab" } as Makerspace} />, (path, init) =>
    String(path).endsWith("/pii-access") ? pii : init?.method ? mutate(path, init) : read);

describe("security settings by lock state and role", () => {
  it("a Space Manager edits an unlocked switch and sees no lock control", async () => {
    securityPanel(security());
    expect(await screen.findByRole("checkbox", { name: /On/ })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /Lock/ })).toBeNull();
  });
  it("a platform lock disables the control and shows who holds it", async () => {
    securityPanel(security({ settings: [setting(false, { floor: false, note: "Insurer", locked_at: "2026-10-26T10:00:00Z" })] }));
    expect(await screen.findByText("Locked by platform: Insurer")).toBeVisible();
    expect(screen.getByRole("checkbox", { name: /Off/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Remove platform lock…" })).toBeNull();
  });
  it("a superadmin removes a lock only after confirming that the space may then loosen it", async () => {
    securityPanel(security({ can_lock: true, edited_as: "platform", settings: [setting(false, { floor: false, note: "", locked_at: "2026-10-26T10:00:00Z" })] }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove platform lock…" }));
    expect(screen.getByText(/can then change this setting to any allowed value/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Remove lock" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][1].method).toBe("DELETE");
  });
  it("a refused change shows the server's sentence in an alert", async () => {
    securityPanel(security(), () => new StructuredApiError(409, { detail: "The platform has locked this setting.", code: "setting_locked" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /On/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The platform has locked this setting.");
  });
  it("controls stay disabled while a change is in flight, so one click sends one PATCH", async () => {
    let finish: (value: unknown) => void = () => undefined;
    securityPanel(security());
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) =>
      String(path).endsWith("/pii-access") ? Promise.resolve(pii) : init?.method ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(security()));
    fireEvent.click(await screen.findByRole("checkbox", { name: /On/ }));
    await waitFor(() => expect(screen.getByRole("checkbox")).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(security({ settings: [setting(false)] }));
  });
});
