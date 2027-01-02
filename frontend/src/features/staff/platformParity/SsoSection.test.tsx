import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { SsoSection } from "./SsoSection";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);

const provider = { id: 3, slug: "keycloak", display_name: "Keycloak", issuer: "https://id.example.org/realms/main",
  jwks_url: "https://id.example.org/certs", client_id: "spaceworks", is_enabled: true, allow_auto_link: false,
  created_at: "2026-10-01T10:00:00Z", updated_at: "2026-10-02T10:00:00Z" };

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><SsoSection /></QueryClientProvider>);
}

describe("SsoSection", () => {
  beforeEach(() => {
    request.mockReset();
    request.mockImplementation(async (_path, init) => (init?.method ? provider : { count: 1, next: null, previous: null, results: [provider] }) as never);
  });

  it("turns a provider off instead of deleting it", async () => {
    renderSection();
    expect(await screen.findByText("Keycloak")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /delete/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Turn off Keycloak" }));
    fireEvent.click(screen.getByRole("button", { name: "Turn off" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/oidc-providers/3",
      { method: "PATCH", body: JSON.stringify({ is_enabled: false }) }, "platform"));
  });

  it("clears a Clerk secret from the list (decision 1054)", async () => {
    const clerk = { ...provider, id: 9, slug: "clerk", display_name: "Clerk", kind: "clerk", client_secret_set: true };
    request.mockImplementation(async (_path, init) => (init?.method ? clerk : { count: 1, next: null, previous: null, results: [clerk] }) as never);
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Clerk" }));
    fireEvent.click(screen.getByRole("button", { name: "Clear the secret of Clerk" }));
    fireEvent.click(screen.getByRole("button", { name: "Clear secret" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/oidc-providers/9",
      { method: "PATCH", body: JSON.stringify({ clear_client_secret: true }) }, "platform"));
  });

  it("replaces a Clerk secret and corrects a mistyped detail, sending only what changed (screens-04 F10)", async () => {
    const clerk = { ...provider, id: 9, slug: "clerk", display_name: "Clerk", kind: "clerk", hosted_project: "https://clerk.example.com", client_secret_set: true };
    request.mockImplementation(async (_path, init) => (init?.method ? clerk : { count: 1, next: null, previous: null, results: [clerk] }) as never);
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Clerk" }));
    expect(screen.getByRole("button", { name: "Save provider" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Replace the client secret/), { target: { value: "rotated" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Client ID/ }), { target: { value: "right-id" } });
    fireEvent.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/oidc-providers/9",
      { method: "PATCH", body: JSON.stringify({ client_id: "right-id", client_secret: "rotated" }) }, "platform"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save provider" })).toBeNull());
  });

  it("offers no clear-secret control without a stored secret or for other kinds", async () => {
    renderSection();
    await screen.findByText("Keycloak");
    expect(screen.queryByRole("button", { name: /Clear the secret/ })).not.toBeInTheDocument();
  });

  it("refuses an issuer that is not https", async () => {
    renderSection();
    fireEvent.click(screen.getByRole("button", { name: "New provider" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Issuer" }), { target: { value: "http://id.example.org" } });
    expect(screen.getByText("The issuer must start with https://.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add provider" })).toBeDisabled();
  });

  it("adds Supabase Auth from its project URL alone (decision 949)", async () => {
    renderSection();
    fireEvent.click(screen.getByRole("button", { name: "New provider" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Kind" }), { target: { value: "supabase" } });
    expect(screen.queryByRole("textbox", { name: "Issuer" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Name on the sign-in button" }), { target: { value: "Supabase" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Short name/ }), { target: { value: "supabase" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Supabase project URL/ }), { target: { value: "https://abcd.supabase.co" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Sign-in choices/ }), { target: { value: "google, github" } });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/oidc-providers", expect.objectContaining({ method: "POST" }), "platform"));
    const body = JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body));
    expect(body).toMatchObject({ kind: "supabase", hosted_project: "https://abcd.supabase.co", upstream_providers: ["google", "github"] });
  });

  it("adds Clerk from its frontend API URL, client ID and write-only secret (decision 1031)", async () => {
    renderSection();
    fireEvent.click(screen.getByRole("button", { name: "New provider" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Kind" }), { target: { value: "clerk" } });
    expect(screen.queryByRole("textbox", { name: "Issuer" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Name on the sign-in button" }), { target: { value: "Clerk" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Short name/ }), { target: { value: "clerk" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Clerk frontend API URL/ }), { target: { value: "http://clerk.example.com" } });
    expect(screen.getByRole("button", { name: "Add provider" })).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: /Clerk frontend API URL/ }), { target: { value: "https://clerk.example.com" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Client ID/ }), { target: { value: "clerk-client" } });
    fireEvent.change(screen.getByLabelText(/Client secret/), { target: { value: "s3cret" } });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/oidc-providers", expect.objectContaining({ method: "POST" }), "platform"));
    const body = JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body));
    expect(body).toMatchObject({ kind: "clerk", hosted_project: "https://clerk.example.com", client_id: "clerk-client", client_secret: "s3cret", allow_auto_link: false });
    expect(body.upstream_providers).toBeUndefined();
  });
});
