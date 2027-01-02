import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ resolve: vi.fn(), attend: vi.fn() }));
vi.mock("./eventsApi", () => ({
  useResolveEventCheckIn: () => ({ mutateAsync: mocks.resolve, isPending: false }),
  useMarkEventAttended: () => ({ mutateAsync: mocks.attend, isPending: false }),
}));
vi.mock("./EventAttendanceTools", () => ({ EventAttendanceTools: () => null }));
vi.mock("./eventCredentials/QuickBadgePrint", () => ({ QuickBadgePrint: ({ name, code }: { name: string; code?: string }) => <p title={code}>Badge for {name}</p> }));

import EventCheckInScanner from "./EventCheckInScanner";

const guest = (id: number, name: string) => ({ registration_id: id, name, status: "registered", event_status: "published", confirmable: true });
beforeEach(() => { vi.clearAllMocks(); mocks.attend.mockResolvedValue({}); });
function scan() {
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "code" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
}

it("screens-01a F17: the previous guest's badge panel closes when the next guest is scanned", async () => {
  mocks.resolve.mockResolvedValueOnce(guest(1, "Asha")).mockResolvedValueOnce(guest(2, "Ben"));
  render(<EventCheckInScanner makerspaceId={3} eventId={8} onClose={vi.fn()} />);
  scan();
  fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
  expect(await screen.findByText("Badge for Asha")).toBeInTheDocument();
  scan();
  expect(await screen.findByText("Ben")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByText("Badge for Asha")).toBeNull());
});

it("hands the scanned ticket code to the badge print, so anyone at the desk gets theirs (unit-scope-wider-1 F4)", async () => {
  mocks.resolve.mockResolvedValueOnce(guest(1, "Asha"));
  render(<EventCheckInScanner makerspaceId={3} eventId={8} onClose={vi.fn()} />);
  scan();
  fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
  expect(await screen.findByText("Badge for Asha")).toHaveAttribute("title", "code");
});
