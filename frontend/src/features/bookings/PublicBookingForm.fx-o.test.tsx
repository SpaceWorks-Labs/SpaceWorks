import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PublicBookingForm } from "./PublicBookingForm";
import type { PublicBookableSpace } from "./publicBookingsApi";

vi.mock("./publicBookingsApi", () => ({
  useSubmitPublicBooking: () => ({
    error: new StructuredApiError(409, { code: "machine_under_repair" }), isPending: false, mutate: vi.fn(),
  }),
}));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

it("explains a repair refusal on the booking form", () => {
  const space = { public_token: "room", name: "Laser bay", approval_mode: "instant", custom_form: null } as PublicBookableSpace;
  render(<PublicBookingForm makerspaceSlug="lab" space={space} showCalendar={false} />);
  expect(screen.getByRole("alert")).toHaveTextContent("This machine is out of service for repair at that time.");
});
