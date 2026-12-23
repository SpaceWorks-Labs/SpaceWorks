import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PublicBookingForm } from "./PublicBookingForm";
import type { PublicBookableSpace } from "./publicBookingsApi";

const mutate = vi.hoisted(() => vi.fn());
vi.mock("./publicBookingsApi", () => ({ useSubmitPublicBooking: () => ({ error: null, isPending: false, mutate }) }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

// screens-07 F15: focus stayed on the button, so a phone or screen reader user missed the error above it.
it("puts the person on the first field to fix, every time the form refuses", () => {
  const space = { public_token: "room", name: "Bay", kind: "bench", approval_mode: "instant", custom_form: null, timezone: "UTC" } as unknown as PublicBookableSpace;
  render(<PublicBookingForm makerspaceSlug="lab" space={space} showCalendar={false} />);
  const book = screen.getByRole("button", { name: "Book this slot" });
  book.focus(); fireEvent.click(book);
  expect(screen.getByLabelText("Starts")).toHaveFocus();
  fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2099-01-01T10:00" } });
  book.focus(); fireEvent.click(book);
  expect(screen.getByLabelText("Ends")).toHaveFocus();
  book.focus(); fireEvent.click(book);
  expect(screen.getByLabelText("Ends")).toHaveFocus();
  expect(mutate).not.toHaveBeenCalled();
});
