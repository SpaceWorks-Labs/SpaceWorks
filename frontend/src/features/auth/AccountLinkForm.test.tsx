import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { ResetPasswordPage } from "../staff/ResetPasswordPage";

// persona-fx-borrowers F7 (decision 2136): the link a walk-in gets from the desk makes their own account.
const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", () => ({ publicV1Request }));
const PASSWORD = "Desk borrower account 2136!";

function open() {
  window.history.replaceState(null, "", "/reset-password#account=tok%3A1");
  render(<MemoryRouter initialEntries={["/reset-password"]}><ResetPasswordPage /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: PASSWORD } });
  fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: PASSWORD } });
  fireEvent.click(screen.getByRole("button", { name: "Make my account" }));
}

beforeEach(() => { publicV1Request.mockReset(); });

it("takes the token out of the address bar and sends it with the chosen password", async () => {
  publicV1Request.mockResolvedValue({ detail: "Password updated." });
  open();
  expect(window.location.hash).toBe("");
  expect(await screen.findByRole("heading", { name: "Your account is ready" })).toBeVisible();
  expect(publicV1Request).toHaveBeenCalledWith("/auth/reset-password", expect.objectContaining({ method: "POST" }));
  expect(JSON.parse(publicV1Request.mock.calls[0][1].body)).toEqual({ account_link: "tok:1", new_password: PASSWORD });
  expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/member");
});

it("a used or replaced link says to ask the space for a new one", async () => {
  publicV1Request.mockRejectedValue(new StructuredApiError(400, { code: "account_link_invalid", detail: "x" }));
  open();
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("This link has been used or is no longer valid. Ask the space to send a new one."));
});

it.each([
  ["account_link_address_taken", "This e-mail address already has an account. Sign in with it. Your desk loans stay on the space's record; ask the desk about them."],
  ["account_link_password_off", "Password sign-in is turned off here, so this link cannot make an account. Ask the desk about your loans."],
])("says what to do when the link cannot make an account (%s)", async (code, sentence) => {
  publicV1Request.mockRejectedValue(new StructuredApiError(400, { code, detail: "x" }));
  open();
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(sentence));
});
