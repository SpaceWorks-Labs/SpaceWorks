import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PasswordRecoveryFlow } from "./PasswordRecoveryFlow";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", () => ({ publicV1Request: request }));

beforeEach(() => { request.mockReset(); });

it.each([
  [new StructuredApiError(400, { code: "password_policy", new_password: ["Choose a stronger password."] }), "Choose a stronger password.", true],
  [new StructuredApiError(400, { code: "invalid", new_password: ["Must stay private."] }), "Invalid or expired verification code.", false],
  // A network block is not about the proof (P7-F3): it says so, and still never marks the password.
  [new StructuredApiError(429, { code: "ip_blocked" }), "Too many failed sign-ins from your network. Try again later.", false],
])("displays password policy only after the recovery proof has been verified", async (error, text, verified) => {
  request.mockResolvedValueOnce({ detail: "Check your email." }).mockRejectedValueOnce(error);
  render(<MemoryRouter><PasswordRecoveryFlow /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
  fireEvent.change(await screen.findByLabelText("Six-digit code"), { target: { value: "123456" } });
  const password = screen.getByLabelText("New password");
  fireEvent.change(password, { target: { value: "Password-attempt-456" } });
  fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "Password-attempt-456" } });
  fireEvent.click(screen.getByRole("button", { name: "Update password" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
  expect(password).toHaveAttribute("aria-invalid", String(verified));
  expect(screen.getByLabelText("Six-digit code")).toHaveValue("123456");
});
