import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CalendarPanel, MachinesPanel } from "./DisplayPanels";
import { DisplayCanvas } from "./DisplayCanvas";
import { sampleState } from "./previewState";
import type { DisplayEvent, MachinesNow } from "./api";

// Screens-09 F5: nobody can scroll a TV, so a long list stops and says how many are left out.
const machines: MachinesNow = { in_use: 29, free: 1, out_of_service: 40,
  items: Array.from({ length: 30 }, (_, i) => ({ name: `M${String(i).padStart(2, "0")}`, type: "Laser", status: i === 29 ? "free" : "in_use" })) };
const event = (i: number, live: boolean): DisplayEvent => ({ token: `${live}${i}`, title: `Event ${live ? "live" : "next"} ${i}`, location: "", delivery_mode: "in_person", live,
  starts_at: "2999-01-01T10:00:00Z", ends_at: "2999-01-01T12:00:00Z" });
afterEach(() => { vi.restoreAllMocks(); });

it("caps the machines, puts free ones first and counts every one left out", () => {
  render(<MachinesPanel data={machines} />);
  const rows = screen.getAllByRole("listitem");
  expect(rows).toHaveLength(18);
  expect(rows[0]).toHaveTextContent("M29");
  expect(screen.getByText("and 52 more machines")).toBeVisible();
});

// persona-fx-workshop F9: read from across the room, and a broken machine stands out without relying on colour alone.
it("shows machine names large and an out-of-service machine as a solid label", () => {
  render(<MachinesPanel data={{ in_use: 0, free: 0, out_of_service: 1, items: [{ name: "Laser A", type: "Laser", status: "out_of_service" }] }} />);
  expect(screen.getByText("Laser A")).toHaveClass("text-4xl", "text-ink");
  expect(screen.getByText("Laser")).toHaveClass("text-2xl");
  expect(screen.getByText("Out of service")).toHaveClass("text-3xl", "bg-danger", "text-on-danger");
});

it("caps live and coming events with their own counts", () => {
  const live = Array.from({ length: 5 }, (_, i) => event(i, true));
  render(<CalendarPanel now={0} timeZone="UTC" data={{ month: "2999-01", live, events: [...live, ...Array.from({ length: 9 }, (_, i) => event(i, false))] }} />);
  expect(screen.getAllByText(/Event live/)).toHaveLength(3);
  expect(screen.getByText("and 2 more live now")).toBeVisible();
  expect(screen.getAllByRole("listitem")).toHaveLength(6);
  expect(screen.getByText("and 3 more events this month")).toBeVisible();
});

it("gives up rows on the real screen until the page fits, but not in the scrolling preview", () => {
  // Each row of three cards is 300 px here, on an 768 px screen: two rows fit.
  vi.spyOn(document.documentElement, "scrollHeight", "get").mockImplementation(() => 100 + Math.ceil(document.querySelectorAll("li").length / 3) * 300);
  const state = { ...sampleState({ panels: ["machines"], layout: "single" } as Parameters<typeof sampleState>[0], "Lab"), machines };
  const view = render(<DisplayCanvas state={state} now={0} fit />);
  expect(screen.getAllByRole("listitem")).toHaveLength(6);
  expect(screen.getByText("and 64 more machines")).toBeVisible();
  view.unmount();
  render(<DisplayCanvas state={state} now={0} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(18);
});

// screens-01a-r6 F2: an event is at its own hour; the zone is named only when it is not the space's.
it("shows a coming event on its own clock and names a zone that is not the space's", () => {
  const at = (i: number, timezone_name: string): DisplayEvent => ({ ...event(i, false), starts_at: "2027-07-15T12:00:00Z", ends_at: "2027-07-15T14:00:00Z", timezone_name });
  render(<CalendarPanel now={0} timeZone="Asia/Kolkata" data={{ month: "2027-07", live: [], events: [at(1, "Europe/Lisbon"), at(2, "Asia/Kolkata")] }} />);
  const [away, here] = screen.getAllByRole("listitem");
  expect(away).toHaveTextContent(/Thu, Jul 15, 1:00\sPM GMT\+1$/);
  expect(here).toHaveTextContent(/Thu, Jul 15, 5:30\sPM$/);
});
