import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { EventAttendanceTools } from "./EventAttendanceTools";

const mutate = vi.fn();
vi.mock("./eventFeedbackApi", () => ({ useCorrectAttendance: () => ({ mutate, reset: vi.fn(), isPending: false, error: null }) }));
vi.mock("./eventsBadgeApi", () => ({ useGenerateEventBadges: () => ({ mutate: vi.fn(), isPending: false, error: null }) }));
beforeEach(() => mutate.mockReset());

it("P5-F8: Correct attendance asks before undoing a check-in", () => {
  const onCorrected = vi.fn();
  render(<EventAttendanceTools eventId={1} makerspaceId={2} registrationId={3} onCorrected={onCorrected} />);
  fireEvent.click(screen.getByRole("button", { name: "Correct attendance" }));
  expect(mutate).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog", { name: "Undo this check-in?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep check-in" }));
  expect(mutate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Correct attendance" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Undo check-in" }));
  expect(mutate).toHaveBeenCalledWith(3, expect.any(Object));
  mutate.mock.calls[0][1].onSuccess();
  expect(onCorrected).toHaveBeenCalled();
});
