import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NotificationDefaultEmails } from "./NotificationDefaultEmails";

const features = [
  { key: "payments", label: "Payments", events: [] },
  { key: "bookings", label: "Bookings", events: [] },
];

describe("NotificationDefaultEmails", () => {
  it("says which messages are sent although the box is unticked, and can stop them", () => {
    const onStop = vi.fn();
    render(<NotificationDefaultEmails features={features} unchosen={["payments"]} busy={false} onStop={onStop} />);

    expect(screen.getByText(/settled price drops/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Stop these e-mails for Payments" }));
    expect(onStop).toHaveBeenCalledWith("payments");
  });

  it("is not shown once the space has made its own choice", () => {
    const { container } = render(
      <NotificationDefaultEmails features={features} unchosen={[]} busy={false} onStop={vi.fn()} />);

    expect(container.textContent).toBe("");
  });
});
