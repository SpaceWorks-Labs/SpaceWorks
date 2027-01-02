import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { apiError } from "../../../lib/api/errors";
import { ProviderForm } from "./ProviderForm";
import { LOGIN_METHODS } from "./providerSpecs";
import type { ProviderSettings } from "./providersApi";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);

const SAVED: ProviderSettings = { provider: "login_methods", values: { password_enabled: true, social_enabled: true, phone_enabled: true,
  self_registration_enabled: true, passkeys_enabled: true }, secrets: [], info: {}, updated_at: null, last_changed: { at: null, by: null }, test: null };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ProviderForm spec={LOGIN_METHODS()} saved={SAVED} /></QueryClientProvider>);
}

beforeEach(() => { request.mockReset(); });

describe("platform sign-in methods (UX-D)", () => {
  it("confirms turning a way in off, naming it, before anything is saved", async () => {
    request.mockResolvedValue({ ...SAVED, values: { ...SAVED.values, password_enabled: false } } as never);
    mount();
    fireEvent.click(screen.getByRole("checkbox", { name: "Password sign-in" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const dialog = await screen.findByRole("dialog", { name: "Turn off these ways to sign in?" });
    expect(within(dialog).getByText(/Turning off: Password sign-in\./)).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn off and save" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/login-methods",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ password_enabled: false }) }), "platform"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("saves turning a way in ON without a confirmation", async () => {
    request.mockResolvedValue(SAVED as never);
    render(<QueryClientProvider client={new QueryClient()}><ProviderForm spec={LOGIN_METHODS()}
      saved={{ ...SAVED, values: { ...SAVED.values, phone_enabled: false } }} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("checkbox", { name: "Phone sign-in (needs platform SMS)" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(request).toHaveBeenCalled());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows a lock-out refusal keyed to a switch under that switch", async () => {
    request.mockRejectedValue(apiError(400, { password_enabled: ["Turning this off would leave an account with no way in."] }));
    mount();
    fireEvent.click(screen.getByRole("checkbox", { name: "Password sign-in" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(await screen.findByRole("button", { name: "Turn off and save" }));
    expect(await screen.findAllByText("Turning this off would leave an account with no way in.")).not.toHaveLength(0);
    // The draft is kept, so the person can correct it rather than start over.
    expect(screen.getByRole("checkbox", { name: "Password sign-in" })).not.toBeChecked();
  });
});
