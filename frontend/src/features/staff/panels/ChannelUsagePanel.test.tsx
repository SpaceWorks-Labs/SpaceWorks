import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChannelUsagePanel } from "./ChannelUsagePanel";

const rows = [
  { makerspace_id: 1, period: "2026-11-01", measure: "session_days", channel: "web", area: "all", value: 6, share_percent: 75 },
  { makerspace_id: 1, period: "2026-11-01", measure: "session_days", channel: "ios", area: "all", value: 2, share_percent: 25 },
  { makerspace_id: 1, period: "2026-11-01", measure: "api_calls", channel: "web", area: "events", value: 40, share_percent: 100 },
];

describe("ChannelUsagePanel", () => {
  it("shows the channel split, the per-space table and the top features", () => {
    render(<ChannelUsagePanel rows={rows} spaceName={id => `Space ${id}`} meta={{ definition: "Counts only." }} />);
    expect(screen.getByText("75%")).toBeTruthy();
    expect(screen.getByText("25%")).toBeTruthy();
    expect(screen.getByText("Counts only.")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Top features by channel" }).textContent).toContain("40");
    expect(screen.getAllByText("Space 1").length).toBeGreaterThan(0);
  });
  it("shows peak distinct counts within a period and identifies the scope and dates in CSV filenames", () => {
    const create = vi.fn(() => "blob:report");
    const revoke = vi.fn();
    const oldCreate = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
    const oldRevoke = Object.getOwnPropertyDescriptor(URL, "revokeObjectURL");
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: create });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revoke });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {
      render(<ChannelUsagePanel rows={["2026-12-01", "2026-12-02"].map(period =>
        ({ measure: "active_accounts", channel: "web", period, value: 1 }))}
        scope="laser-lab" period={{ start: "2026-12-01", end: "2026-12-02", grain: "day" }} />);
      const peak = within(screen.getByRole("region", { name: "Peak active accounts by channel" }));
      expect(peak.getByRole("heading", { name: "Peak active accounts per day" })).toBeVisible();
      expect(peak.getByText("1")).toBeVisible();
      expect(peak.queryByText("2")).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
      expect((click.mock.contexts[0] as HTMLAnchorElement).download)
        .toBe("web-and-app-use-laser-lab-2026-12-01-2026-12-02-day.csv");
    } finally {
      click.mockRestore();
      if (oldCreate) Object.defineProperty(URL, "createObjectURL", oldCreate);
      else Reflect.deleteProperty(URL, "createObjectURL");
      if (oldRevoke) Object.defineProperty(URL, "revokeObjectURL", oldRevoke);
      else Reflect.deleteProperty(URL, "revokeObjectURL");
    }
  });

  it("explains an empty period instead of drawing nothing", () => {
    render(<ChannelUsagePanel rows={[]} />);
    expect(screen.queryByText("75%")).toBeNull();
  });
});
