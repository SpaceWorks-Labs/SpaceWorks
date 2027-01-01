import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, useLocation } from "react-router-dom";

import { StructuredApiError } from "../../lib/api/errors";
import { ResetPasswordPage } from "../staff/ResetPasswordPage";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));

vi.mock("../../lib/api", () => ({ publicV1Request }));

const ACKNOWLEDGEMENT =
  "If an account exists for that email, a password reset request has been accepted.";
const EMAIL = "member@example.test";
const PASSWORD = "New-password-419!";

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

function renderPage(route = "/reset-password") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ResetPasswordPage />
      <LocationProbe />
    </MemoryRouter>,
  );
}

function fillPassword(prefix = "") {
  fireEvent.change(screen.getByLabelText(`${prefix}New password`), {
    target: { value: PASSWORD },
  });
  fireEvent.change(screen.getByLabelText(`${prefix}Confirm password`), {
    target: { value: PASSWORD },
  });
}

async function reachConfirmation() {
  publicV1Request.mockResolvedValueOnce({ detail: ACKNOWLEDGEMENT });
  renderPage();
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
  fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
  expect(await screen.findByRole("heading", { name: "Enter your recovery code" })).toBeInTheDocument();
}

describe("password recovery", () => {
  beforeEach(() => { publicV1Request.mockReset(); });

  afterEach(() => vi.useRealTimers());

  it("lets a member correct a mistyped email without saying whether it has an account (screens-08 F2)", async () => {
    await reachConfirmation();
    expect(screen.getByText(`Email you entered: ${EMAIL}`)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Six-digit code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Use a different email" }));
    expect(screen.getByLabelText("Email")).toHaveValue(EMAIL);
    expect(screen.getByLabelText("Email")).toBeEnabled();
    publicV1Request.mockResolvedValueOnce({ detail: ACKNOWLEDGEMENT });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "right@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
    expect(await screen.findByText("Email you entered: right@example.test")).toBeInTheDocument();
    expect(screen.getByText(ACKNOWLEDGEMENT)).toBeInTheDocument();
    expect(screen.getByLabelText("Six-digit code")).toHaveValue("");
  });

  it.each([
    ["/reset-password", "/member"],
    ["/reset-password?return=%2Fm%2Flab%2Fadmin", "/m/lab/admin"],
    ["/reset-password?return=https%3A%2F%2Fevil.example%2Fadmin", "/member"],
    ["/reset-password?return=%2F%2Fevil.example", "/member"],
  ])("%s goes back to %s, never outside this site (screens-08-r2 F2)", (route, target) => {
    renderPage(route);
    expect(screen.getByRole("link", { name: "Back to sign in" })).toHaveAttribute("href", target);
  });

  it("moves focus with the steps, not on the first load (screens-08-r2 F10)", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: ACKNOWLEDGEMENT });
    renderPage();
    expect(document.body).toHaveFocus();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
    fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
    // The focus moves in an effect, a moment after the field is there.
    const code = await screen.findByLabelText("Six-digit code");
    await waitFor(() => expect(code).toHaveFocus());
    fireEvent.click(screen.getByRole("button", { name: "Use a different email" }));
    expect(screen.getByLabelText("Email")).toHaveFocus();
  });

  it("advances through all three steps while carrying email outside the URL", async () => {
    publicV1Request
      .mockResolvedValueOnce({ detail: ACKNOWLEDGEMENT })
      .mockResolvedValueOnce({ detail: "Password updated." });
    renderPage();

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
    fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));

    expect(await screen.findByText(ACKNOWLEDGEMENT)).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/reset-password");
    expect(screen.getByTestId("location")).not.toHaveTextContent(EMAIL);
    expect(JSON.parse(publicV1Request.mock.calls[0][1].body)).toEqual({ email: EMAIL });

    fireEvent.change(screen.getByLabelText("Six-digit code"), { target: { value: "123456" } });
    fillPassword();
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));

    expect(await screen.findByRole("heading", { name: "Password updated" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/member");
    expect(JSON.parse(publicV1Request.mock.calls[1][1].body)).toEqual({
      email: EMAIL,
      code: "123456",
      new_password: PASSWORD,
    });
  });

  it.each([
    // Rejections arrive as StructuredApiError, as publicV1Request throws them.
    ["wrong code", new StructuredApiError(400, { code: "invalid", detail: ["Invalid or expired verification code."] })],
    ["unknown address", new StructuredApiError(400, { code: "invalid", detail: ["An account was not found."] })],
    ["password policy", new StructuredApiError(400, { new_password: ["Choose a stronger password."] })],
  ])("renders the same generic message for a %s rejection", async (_label, rejection) => {
    await reachConfirmation();
    publicV1Request.mockRejectedValueOnce(rejection);
    fireEvent.change(screen.getByLabelText("Six-digit code"), { target: { value: "654321" } });
    fillPassword();
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid or expired verification code.",
    );
  });

  it("replaces the request form with the deployment-level unavailable state", async () => {
    publicV1Request.mockRejectedValueOnce({
      code: "recovery_unavailable",
      detail: "Password recovery is unavailable.",
    });
    const view = renderPage();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
    fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Password recovery is unavailable on this deployment — contact your makerspace staff",
    );
    expect(view.container.querySelector("form")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
  });

  it("keeps legacy query links working with the legacy payload", async () => {
    publicV1Request.mockResolvedValueOnce({ detail: "Password updated." });
    renderPage("/reset-password?uid=user-42&token=legacy-token");

    expect(screen.getByRole("heading", { name: "Set a new password" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
    fillPassword();
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));

    await waitFor(() => expect(publicV1Request).toHaveBeenCalledTimes(1));
    expect(JSON.parse(publicV1Request.mock.calls[0][1].body)).toEqual({
      uid: "user-42",
      token: "legacy-token",
      new_password: PASSWORD,
    });
  });

  it("disables resend for the visible cooldown and then re-enables it", async () => {
    vi.useFakeTimers();
    publicV1Request.mockResolvedValueOnce({ detail: ACKNOWLEDGEMENT });
    renderPage();

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
    });

    expect(screen.getByRole("button", { name: "Request another code in 60s" })).toHaveAttribute("aria-disabled", "true");
    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.getByRole("button", { name: "Request another code" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Request another code" })).not.toHaveAttribute("aria-disabled");
  });
  it("ignores repeated Enter submissions while the code request is pending", async () => {
    publicV1Request.mockImplementation(() => new Promise(() => {}));
    const view = renderPage();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: EMAIL } });
    fireEvent.click(screen.getByRole("button", { name: "Request recovery code" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Requesting/ })).toBeDisabled());
    fireEvent.submit(view.container.querySelector("form")!);
    fireEvent.submit(view.container.querySelector("form")!);
    expect(publicV1Request).toHaveBeenCalledTimes(1);
  });

});
