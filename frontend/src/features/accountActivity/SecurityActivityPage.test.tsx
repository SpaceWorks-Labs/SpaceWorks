import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { SecurityActivityPage } from "./SecurityActivityPage";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(),
}));

it("shows descriptive security labels and a neutral fallback for unknown actions", async () => {
  const actions = ["auth.password_changed", "auth.mfa_recovery_used", "auth.hosted_idp_linked", "auth.future_action"];
  vi.mocked(memberRequest).mockResolvedValue({
    count: actions.length,
    results: actions.map((action, id) => ({ id, action, created_at: "2026-10-18T10:00:00Z" })),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter><QueryClientProvider client={client}><SecurityActivityPage /></QueryClientProvider></MemoryRouter>);
  for (const label of ["Password changed", "Recovery code used", "Hosted identity provider linked", "Account security event"]) {
    expect(await screen.findByRole("heading", { name: label })).toBeVisible();
  }
  expect(screen.queryByText(/future.action/i)).not.toBeInTheDocument();
  expect(memberRequest).toHaveBeenCalledWith("/member/security-activity/?page=1");
  // screens-08 F31: the remedies are on the screen a worried person opens.
  expect(screen.getByRole("link", { name: "Change your password" })).toHaveAttribute("href", "/reset-password?return=%2F"); // and back here (screens-08-r2 F2)
  expect(screen.getByRole("link", { name: "Sign out everywhere" })).toHaveAttribute("href", "/mfa#sessions"); // the words of the button there (r2 F7)
});
