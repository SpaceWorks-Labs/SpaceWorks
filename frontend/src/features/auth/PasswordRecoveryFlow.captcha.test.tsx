import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): forgot-password and reset-password are CAPTCHA routes
// (backend accounts/turnstile.py). A refusal asking for the check used to end recovery with
// "This content is no longer available for your access."; it now shows the check.
const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), publicV1Request }));

import { apiError } from "../../lib/api/errors";
import { PasswordRecoveryFlow } from "./PasswordRecoveryFlow";

beforeEach(() => { publicV1Request.mockReset(); });

function requestCode() {
  render(<MemoryRouter><PasswordRecoveryFlow /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
}

it("shows the person check when recovery asks for it, not a dead end", async () => {
  publicV1Request.mockRejectedValueOnce(apiError(400, { code: "captcha_required", detail: "Captcha required.", turnstile_site_key: "site-key", turnstile_action: "reset" }));
  requestCode();
  expect(await screen.findByRole("group", { name: "Confirm you're a person" })).toBeInTheDocument();
  expect(screen.queryByText("This content is no longer available for your access.")).toBeNull();
  expect(screen.getByLabelText("Email")).toHaveValue("member@example.test");
});

it("explains a validation refusal in plain words and keeps the email", async () => {
  publicV1Request.mockRejectedValueOnce(apiError(400, { email: ["Enter a valid email address."] }));
  requestCode();
  expect(await screen.findByRole("alert")).toHaveTextContent("Enter a valid email address.");
  expect(screen.getByLabelText("Email")).toHaveValue("member@example.test");
});

it("offers try-again copy on a throttle or server failure", async () => {
  publicV1Request.mockRejectedValueOnce(apiError(429, { detail: "Request was throttled." }));
  requestCode();
  expect(await screen.findByRole("alert")).toHaveTextContent("Unable to request password recovery. Please try again.");
});
