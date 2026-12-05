import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { publicWidgetVisible, type PublicStatsMetric } from "./api";
import { formatCount, formatMetric, HeadlineRow, metricsFor, PeriodTiles } from "./StatsMetrics";
import { BarChart, CompactList, formatNumber } from "./StatsParts";

const metric = (key: string, section: PublicStatsMetric["section"], over: Partial<PublicStatsMetric> = {}): PublicStatsMetric =>
  ({ key, section, label: key, kind: "count", value: 5, suppressed: false, ...over }) as PublicStatsMetric;

describe("public stats counts", () => {
  it("never shows a suppressed count as a number", () => {
    expect(formatCount({ value: 2, suppressed: true })).toBe("Fewer than 3");
    expect(formatCount({ value: null, suppressed: false })).toBe("Fewer than 3");
    expect(formatCount(undefined)).toBe("Not tracked");
    expect(formatCount({ value: 1200, suppressed: false })).toBe(formatNumber(1200));
  });

  it("writes hours with a unit and counts without one", () => {
    expect(formatMetric(metric("machines.hours", "machines", { kind: "hours", value: 12.5 }))).toMatch(/12[.,]5 h/);
    expect(formatMetric(metric("events.held", "events", { value: 7 }))).toBe("7");
    expect(formatMetric(metric("community.bookings", "community", { value: null, suppressed: true }))).toBe("Fewer than 3");
  });

  it("filters metrics to one section", () => {
    const all = [metric("a", "events"), metric("b", "machines"), metric("c", "events")];
    expect(metricsFor(all, "events").map(item => item.key)).toEqual(["a", "c"]);
    expect(metricsFor(all, "printing")).toEqual([]);
  });

  it("hides a widget only when its switch is explicitly false", () => {
    expect(publicWidgetVisible(undefined, "x")).toBe(true);
    expect(publicWidgetVisible({ y: false }, "x")).toBe(true);
    expect(publicWidgetVisible({ x: false }, "x")).toBe(false);
  });
});

describe("PeriodTiles and HeadlineRow", () => {
  it("labels period figures with the period and snapshot figures with 'now'", () => {
    render(<PeriodTiles period="November 2026" metrics={[
      metric("events.held", "events", { label: "Events held" }), metric("events.upcoming", "events", { label: "Upcoming events" })]} />);
    expect(screen.getByText("Events held, November 2026")).toBeVisible();
    expect(screen.getByText("Upcoming events now")).toBeVisible();
  });

  it("renders nothing for an empty section or an empty headline row", () => {
    const first = render(<PeriodTiles period="p" metrics={[]} />);
    expect(first.container).toBeEmptyDOMElement();
    const second = render(<HeadlineRow period="p" metrics={[]} />);
    expect(second.container).toBeEmptyDOMElement();
  });

  it("shows 'Right now' for the library and upcoming events and the period for the rest", () => {
    render(<HeadlineRow period="November 2026" metrics={[
      metric("lending.library", "lending", { label: "Items in the library" }), metric("events.held", "events", { label: "Events held" })]} />);
    const region = screen.getByRole("region", { name: "Headline numbers" });
    expect(within(region).getByText("Right now")).toBeVisible();
    expect(within(region).getByText("November 2026")).toBeVisible();
  });
});

describe("BarChart and CompactList", () => {
  it("offers the figures as a table for screen readers and the bars as decoration", () => {
    const { container } = render(<BarChart valueLabel="hours" rows={[{ label: "Oct", value: 4 }, { label: "Nov", value: 8 }]} />);
    expect(container.querySelector("[aria-hidden='true']")).not.toBeNull();
    const table = screen.getByRole("table");
    expect(within(table).getByRole("rowheader", { name: "Nov" })).toBeInTheDocument();
    expect(within(table).getAllByRole("row")).toHaveLength(3);
  });

  it("says there is no data instead of drawing empty bars", () => {
    render(<BarChart valueLabel="hours" rows={[{ label: "Oct", value: 0 }]} />);
    expect(screen.getByText("No chart data yet. Activity will appear as jobs are recorded.")).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("lists rows, or shows the empty message", () => {
    const { rerender } = render(<CompactList empty="Nothing yet" rows={[{ label: "Laser", value: "3 h" }]} />);
    expect(screen.getByText("Laser")).toBeVisible();
    expect(screen.getByText("3 h")).toBeVisible();
    rerender(<CompactList empty="Nothing yet" rows={[]} />);
    expect(screen.getByText("Nothing yet")).toBeVisible();
  });
});
