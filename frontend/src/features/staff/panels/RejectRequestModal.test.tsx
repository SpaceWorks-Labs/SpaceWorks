import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RejectRequestModal } from "./QueuesModals";

describe("rejecting a request (journeys-leads-2 F4)", () => {
  it("says who reads the reason before staff type it", () => {
    render(<RejectRequestModal open row={null} onClose={vi.fn()} onSubmit={vi.fn()} pending={false} error="" />);
    const field = screen.getByRole("textbox", { name: /Reason/ });
    expect(field).toHaveAccessibleDescription("The person who asked sees this.");
  });
});
