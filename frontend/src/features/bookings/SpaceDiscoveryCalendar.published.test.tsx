import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SpaceDiscoveryCalendar } from "./SpaceDiscoveryCalendar";
import { usePublicAvailability, type PublicBookableSpace } from "./publicBookingsApi";
import * as dates from "../discovery/useDiscoveryState";
import { useLayoutMedia } from "../../components/layouts/useLayoutMedia";

vi.mock("./publicBookingsApi", () => ({ usePublicAvailability: vi.fn() }));
vi.mock("../../components/layouts/useLayoutMedia", () => ({ useLayoutMedia: vi.fn() }));
const space = { public_token: "bench", name: "Bench", show_public_availability: true, show_public_booker_names: false } as PublicBookableSpace;
const interval = { starts_at: "2026-10-16T10:00:00", ends_at: "2026-10-16T12:00:00", booker_name: null };
const ready = (availability: unknown) => ({ data: { availability }, isLoading: false, error: null }) as unknown as ReturnType<typeof usePublicAvailability>;
const NOT_PUBLISHED = /Availability is not published/;

beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-10-01T00:00:00Z"));
  vi.mocked(usePublicAvailability).mockReset();
  vi.mocked(usePublicAvailability).mockReturnValue(ready([interval]));
  vi.mocked(useLayoutMedia).mockReturnValue(false);
});
afterEach(() => { vi.restoreAllMocks(); });

it("never queries availability and says it is not published while the space's public availability switch is off", () => {
  render(<SpaceDiscoveryCalendar slug="lab" space={{ ...space, show_public_availability: false }} month="2026-10" />);
  expect(screen.getByText(NOT_PUBLISHED)).toBeVisible();
  expect(vi.mocked(usePublicAvailability).mock.calls.length).toBeGreaterThan(0);
  expect(vi.mocked(usePublicAvailability).mock.calls.every(args => args[4] === false)).toBe(true);
  expect(screen.queryByText(/Booked/)).toBeNull();
});

it("shows the not-published message, and no bookings, when the server answers with a null availability (source off)", () => {
  vi.mocked(usePublicAvailability).mockReturnValue(ready(null));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" />);
  expect(screen.getByText(NOT_PUBLISHED)).toBeVisible();
  expect(screen.queryByText(/Booked/)).toBeNull();
  expect(screen.queryByText(/No confirmed bookings are published/)).toBeNull();
});

it("shows the not-published message when only the second bounded window answers null", () => {
  vi.spyOn(dates, "monthWindow").mockReturnValue({ start: new Date("2026-10-01T00:00:00Z"), end: new Date("2026-11-01T01:00:00Z") });
  vi.mocked(usePublicAvailability).mockReturnValueOnce(ready([interval])).mockReturnValueOnce(ready(null));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" />);
  expect(screen.getByText(NOT_PUBLISHED)).toBeVisible();
  expect(screen.queryByText(/Booked/)).toBeNull();
});

it("says no confirmed bookings are published for an empty published month", () => {
  vi.mocked(usePublicAvailability).mockReturnValue(ready([]));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" />);
  expect(screen.getByText("No confirmed bookings are published in this month.")).toBeVisible();
  expect(screen.queryByText(NOT_PUBLISHED)).toBeNull();
});

it("renders phones as a day-grouped agenda sorted by start time, hiding booker names while names are not public", () => {
  vi.mocked(usePublicAvailability).mockReturnValue(ready([
    { starts_at: "2026-10-17T09:00:00", ends_at: "2026-10-17T10:00:00", booker_name: "Late Name" },
    { ...interval, booker_name: "Asha" },
  ]));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" />);
  const agenda = screen.getByRole("region", { name: "Bench published bookings" });
  const items = Array.from(agenda.querySelectorAll("li")).map(item => item.textContent ?? "");
  expect(items).toHaveLength(2);
  expect(items.every(item => item.startsWith("Booked "))).toBe(true);
  const days = Array.from(agenda.querySelectorAll("p.eyebrow")).map(day => day.textContent ?? "");
  expect(days).toHaveLength(2);
  expect(days[0]).toMatch(/16/);
  expect(days[1]).toMatch(/17/);
  expect(agenda.textContent).not.toMatch(/Asha|Late Name/);
});
