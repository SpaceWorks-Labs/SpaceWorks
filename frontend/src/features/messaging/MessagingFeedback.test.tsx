import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { MessagingError } from "./MessagingFeedback";

function failure(code: string, detail = "server text") {
  return new StructuredApiError(409, { detail, code });
}

describe("MessagingError", () => {
  it("renders nothing without an error", () => {
    const { container } = render(<MessagingError error={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("explains a sender that is already taken", () => {
    render(<MessagingError error={failure("sender_in_use")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("This sender is already in use. Choose a different sender.");
  });

  it("tells the member to verify their phone for either unverified-phone code", () => {
    for (const code of ["phone_not_verified", "phone_unverified"]) {
      const { unmount } = render(<MessagingError error={failure(code)} />);
      expect(screen.getByRole("alert")).toHaveTextContent("Verify your phone first, then turn messaging on again.");
      unmount();
    }
  });

  it("falls back to the server message for anything else", () => {
    const error = failure("other", "Quota reached");
    render(<MessagingError error={error} />);
    expect(screen.getByRole("alert")).toHaveTextContent(error.message);
    expect(screen.queryByText(/sender/)).toBeNull();
  });
});
