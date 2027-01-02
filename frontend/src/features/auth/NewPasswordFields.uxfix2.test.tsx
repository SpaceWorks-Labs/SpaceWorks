import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { NewPasswordFields } from "./NewPasswordFields";

function Harness() {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  return <NewPasswordFields idPrefix="t" newPassword={password} confirmPassword={confirm} onNewPasswordChange={setPassword} onConfirmPasswordChange={setConfirm} />;
}

// UX-PRO A4: errors wait until the field is left once, are tied to it, and never interrupt as an alert.
it("shows the length and mismatch errors only after leaving each field, tied to it", () => {
  render(<Harness />);
  const password = screen.getByLabelText("New password");
  fireEvent.change(password, { target: { value: "abc" } });
  expect(screen.queryByText("Password must be at least 8 characters.")).toBeNull();
  fireEvent.blur(password);
  expect(screen.getByText("Password must be at least 8 characters.")).toBeVisible();
  expect(password).toHaveAttribute("aria-invalid", "true");
  expect(password).toHaveAccessibleDescription("Password must be at least 8 characters.");
  const confirm = screen.getByLabelText("Confirm password");
  fireEvent.change(confirm, { target: { value: "abd" } });
  expect(screen.queryByText("Passwords do not match.")).toBeNull();
  fireEvent.blur(confirm);
  expect(screen.getByText("Passwords do not match.")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.change(confirm, { target: { value: "abc" } });
  expect(screen.queryByText("Passwords do not match.")).toBeNull();
});

it("lets both passwords be revealed", () => {
  render(<Harness />);
  const [first] = screen.getAllByRole("button", { name: "Show password" });
  fireEvent.click(first);
  expect(screen.getByLabelText("New password")).toHaveAttribute("type", "text");
  expect(screen.getAllByRole("button", { name: /password/ })).toHaveLength(2);
});
