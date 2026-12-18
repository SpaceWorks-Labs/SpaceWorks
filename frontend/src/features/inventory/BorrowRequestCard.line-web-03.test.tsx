import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BorrowRequestCard } from "./BorrowRequestCard";
import { ContactFields, type ContactDetails } from "./ContactFields";

const props = {
  canSubmit: false, items: [], requestedFor: "", submitPending: false, submitted: false, totalItems: 0,
  onClear: vi.fn(), onRequestedForChange: vi.fn(), onSubmit: vi.fn(),
};

it("announces failed and successful borrowing requests", () => {
  const { rerender } = render(<BorrowRequestCard {...props} submitError="Could not submit" />);
  expect(screen.getByRole("alert")).toHaveTextContent("Could not submit");
  rerender(<BorrowRequestCard {...props} submitted />);
  expect(screen.getByRole("status")).toHaveTextContent("Request submitted");
});

it("caps the request purpose at the same length as the API", () => {
  render(<BorrowRequestCard {...props} />);
  expect(screen.getByRole("textbox", { name: "Request purpose" })).toHaveAttribute("maxlength", "500");
});

it("asks for a numeric keyboard and automatic filling of the emailed code", () => {
  const contact: ContactDetails = {
    name: "", phone: "", email: "", code: "", codePending: false, codeSent: false,
    onNameChange: vi.fn(), onPhoneChange: vi.fn(), onEmailChange: vi.fn(), onCodeChange: vi.fn(), onSendCode: vi.fn(),
  };
  render(<ContactFields contact={contact} />);
  expect(screen.getByLabelText("Email code")).toHaveAttribute("inputmode", "numeric");
  expect(screen.getByLabelText("Email code")).toHaveAttribute("autocomplete", "one-time-code");
});
