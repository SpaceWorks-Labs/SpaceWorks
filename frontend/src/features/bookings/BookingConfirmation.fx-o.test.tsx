import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BookingConfirmation } from "./BookingConfirmation";
import { downloadBookingFile } from "./bookingConfirmationApi";

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn().mockResolvedValue(new Blob(["qr"])) }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  memberRequest: request, memberRequestBlob: blob, getAccessToken: () => null }));

const booking = { space_name: "Laser Room", starts_at: "2026-12-13T23:00:00Z", ends_at: "2026-12-14T00:00:00Z",
  timezone: "Asia/Kolkata", status: "confirmed", qr_value: "private-qr", google_calendar_url: "https://calendar.example.test" };

it("asks for explicit confirmation before replacing a booking QR", async () => {
  request.mockResolvedValue(booking);
  render(<QueryClientProvider client={new QueryClient()}><BookingConfirmation slug="lab" token="token" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Replace private QR" }));
  const confirm = await screen.findByRole("dialog", { name: "Replace the private QR?" });
  expect(confirm).toHaveTextContent("Any printed pass or saved QR");
  expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  fireEvent.click(within(confirm).getByRole("button", { name: "Replace QR" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/public/lab/my-bookings/token/rotate-checkin/",
    { method: "POST", body: "{}" }));
});

it.each(["ics", "pdf", "png"] as const)("names a %s download with the room and booking's local date", async kind => {
  const names: string[] = [];
  vi.stubGlobal("URL", Object.assign(class extends URL {}, {
    createObjectURL: vi.fn().mockReturnValue("blob:booking"), revokeObjectURL: vi.fn(),
  }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  try {
    await downloadBookingFile("lab", "token", kind, booking);
    expect(names).toEqual(["laser-room-2026-12-14." + kind]);
  } finally {
    click.mockRestore();
    vi.unstubAllGlobals();
  }
});
