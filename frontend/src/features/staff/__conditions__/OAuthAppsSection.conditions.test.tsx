import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { OAuthAppsSection } from "../OAuthAppsSection";
import { isUsable } from "../../../test/controls";

// UIEB-EP: a space's registered OAuth apps (register, switch on/off, delete). Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const app = (over: object = {}) => ({ id: 3, name: "Door bot", client_id: "cid-3", client_type: "confidential", redirect_uris: ["https://a.example/cb"],
  allowed_scopes: ["account:read"], is_active: true, ...over });
function show(apps: unknown[]) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => {
    if (!init?.method) return Promise.resolve(apps);
    if (init.method === "POST") return Promise.resolve({ ...app({ id: 9, name: "New app" }), client_secret: "s3cret-value" });
    return Promise.resolve(undefined);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><OAuthAppsSection makerspaceId={5} /></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("OAuth apps by state", () => {
  it("no apps: explains how people connect one", async () => {
    show([]);
    expect(await screen.findByText("No apps registered. People connect an app from its sign-in button.")).toBeVisible();
  });
  it("register needs a name, a redirect address and a scope", async () => {
    show([]);
    await screen.findByText(/No apps registered/);
    const button = screen.getByRole("button", { name: "Register app" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(screen.getByLabelText("App name"), { target: { value: "New app" } });
    expect(button).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(screen.getByLabelText("Redirect URIs (https, one per line)"), { target: { value: "https://a.example/cb" } });
    expect(isUsable(button)).toBe(true);
  });
  it("registering shows the client ID and the secret once, then reloads the list", async () => {
    const invalidate = show([]);
    await screen.findByText(/No apps registered/);
    fireEvent.change(screen.getByLabelText("App name"), { target: { value: "New app" } });
    fireEvent.change(screen.getByLabelText("Redirect URIs (https, one per line)"), { target: { value: "https://a.example/cb" } });
    fireEvent.click(screen.getByRole("button", { name: "Register app" }));
    expect(await screen.findByText("s3cret-value")).toBeVisible();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["oauth-apps", 5] });
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText("s3cret-value")).toBeNull();
  });
  it("an active app offers Switch off and an off app offers Switch on", async () => {
    show([app(), app({ id: 4, name: "Old bot", is_active: false })]);
    expect(await screen.findByRole("button", { name: "Switch off" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Switch on" })).toBeVisible();
  });
  it("switching an app off sends the new state and reloads the list", async () => {
    const invalidate = show([app()]);
    fireEvent.click(await screen.findByRole("button", { name: "Switch off" }));
    // screens-01b F34: everyone who connected it loses it, so it asks first.
    fireEvent.click(within(screen.getByRole("dialog", { name: /^Switch off/ })).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/oauth-apps/3", expect.objectContaining({ method: "PATCH", body: JSON.stringify({ is_active: false }) })));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["oauth-apps", 5] }));
  });
  it("delete confirms first and says everyone loses the connection", async () => {
    show([app()]);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(api.staffRequest.mock.calls.some(call => call[1]?.method === "DELETE")).toBe(false);
    const dialog = screen.getByRole("dialog", { name: "Delete this app?" });
    expect(within(dialog).getByText("Everyone who connected it loses the connection at once.")).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/oauth-apps/3", expect.objectContaining({ method: "DELETE" })));
  });
  it("a refused switch shows the server's sentence instead of failing silently", async () => {
    show([app()]);
    const button = await screen.findByRole("button", { name: "Switch off" });
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Only a Space Manager can change apps.", code: "forbidden" }));
    fireEvent.click(button);
    fireEvent.click(within(screen.getByRole("dialog", { name: /^Switch off/ })).getByRole("button", { name: "Switch off" }));
    expect(await screen.findByText("Only a Space Manager can change apps.")).toBeVisible();
  });
  it("a refused delete shows the server's sentence instead of failing silently", async () => {
    show([app()]);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This app is still in use.", code: "in_use" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete this app?" })).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("This app is still in use.")).toBeVisible();
  });
  it("registers once while the request is in flight", async () => {
    show([]);
    await screen.findByText(/No apps registered/);
    fireEvent.change(screen.getByLabelText("App name"), { target: { value: "New app" } });
    fireEvent.change(screen.getByLabelText("Redirect URIs (https, one per line)"), { target: { value: "https://a.example/cb" } });
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.click(screen.getByRole("button", { name: "Register app" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Registering/ })).toBeDisabled());
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish({ ...app(), client_secret: "" });
  });
});
