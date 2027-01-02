import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { expectNoA11yViolations } from "../../test/axe";
import { ChangeEmail } from "./ChangeEmail";
import { ConfirmEmailPage } from "./ConfirmEmailPage";

const api = vi.hoisted(() => ({ staff: vi.fn(), member: vi.fn(), refresh: vi.fn(), clear: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: api.staff, memberRequest: api.member, refreshAccessToken: api.refresh, clearAccessToken: api.clear }));

const show = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const refused = (status: number, body: { detail?: string; code?: string; email?: string[] }) => new StructuredApiError(status, body);

beforeEach(() => {
  Object.values(api).forEach(mock => mock.mockReset());
  api.staff.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { email: "old@example.test", email_verified: true } : { detail: "sent" }));
  api.refresh.mockResolvedValue(true);
  window.history.replaceState(null, "", "/security/email#token=signed.change.token");
});
afterEach(() => { document.head.querySelectorAll('meta[name="referrer"]').forEach(meta => meta.remove()); });

it("shows the current address and asks for a link to the new one", async () => {
  const { container } = show(<ChangeEmail />);
  expect(await screen.findByText("Your address is old@example.test.")).toBeVisible();
  const send = screen.getByRole("button", { name: "Send the link" });
  expect(send).toBeDisabled();
  fireEvent.change(screen.getByLabelText("New e-mail address"), { target: { value: " new@example.test " } });
  fireEvent.click(send);
  expect(await screen.findByText(/We sent an e-mail to new@example\.test\./)).toBeVisible();
  expect(api.staff).toHaveBeenCalledWith("/auth/email-change", { method: "POST", body: JSON.stringify({ email: "new@example.test" }) });
  await expectNoA11yViolations(container);
});

it("ties a refused address to its field", async () => {
  api.staff.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ email: "" })
    : Promise.reject(refused(400, { email: ["Enter a valid email address."] })));
  show(<ChangeEmail />);
  expect(await screen.findByText("Your account has no e-mail address yet.")).toBeVisible();
  const field = screen.getByLabelText("New e-mail address");
  fireEvent.change(field, { target: { value: "nope" } });
  fireEvent.click(screen.getByRole("button", { name: "Send the link" }));
  await waitFor(() => expect(field).toHaveAttribute("aria-invalid", "true"));
  expect(field).toHaveAccessibleDescription(/Enter a valid email address\./);
});

it("changes nothing until the button, then says to sign in again", async () => {
  api.member.mockResolvedValue({ email: "new@example.test", signed_out: true });
  const { container } = show(<ConfirmEmailPage />);
  const use = await screen.findByRole("button", { name: "Use this address" });
  expect(window.location.hash).toBe("");
  expect(document.head.querySelector('meta[name="referrer"]')).toHaveAttribute("content", "no-referrer");
  expect(api.member).not.toHaveBeenCalled();
  await expectNoA11yViolations(container);
  fireEvent.click(use);
  expect(await screen.findByRole("heading", { level: 1, name: "Your e-mail address is changed" })).toBeVisible();
  expect(api.member).toHaveBeenCalledWith("/auth/email-change/confirm", { method: "POST", body: JSON.stringify({ token: "signed.change.token" }) });
  expect(api.clear).toHaveBeenCalled();
  expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/member");
});

it("asks a signed-out person to sign in and never sends the token", async () => {
  api.refresh.mockResolvedValue(false);
  show(<ConfirmEmailPage />);
  expect(await screen.findByText(/Sign in to the account that asked for this change/)).toBeVisible();
  expect(api.member).not.toHaveBeenCalled();
});

it("explains a link that no longer works", async () => {
  api.member.mockRejectedValue(refused(400, { code: "email_change_link_invalid", detail: "x" }));
  show(<ConfirmEmailPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Use this address" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Ask for a new one on your account security page.");
});

it.each([["the form", <ChangeEmail />], ["the confirmation", <ConfirmEmailPage />]])("warns about the old mailbox before the change on %s", async (_name, ui) => {
  api.staff.mockResolvedValue({ email: "old@example.test", email_verified: true, email_undo_days: 9 });
  show(ui);
  expect(await screen.findByText(/For 9 days after the change, whoever reads your old mailbox can bring the old address back\./)).toBeVisible();
  expect(api.member).not.toHaveBeenCalled();
});

it("does not warn when the old address was never confirmed", async () => {
  api.staff.mockResolvedValue({ email: "old@example.test", email_verified: false, email_undo_days: 9 });
  show(<ChangeEmail />);
  expect(await screen.findByText("Your address is old@example.test.")).toBeVisible();
  expect(screen.queryByText(/whoever reads your old mailbox/)).not.toBeInTheDocument();
});

it("says what stays and what to use before the change", async () => {
  const { unmount } = show(<ChangeEmail />);
  expect(await screen.findByText(/Open invitations and ticket links sent to your old address/)).toBeVisible();
  unmount();
  show(<ConfirmEmailPage />);
  expect(await screen.findByText(/Linked sign-in providers stay linked/)).toBeVisible();
});
