import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PlatformNoticeBanners } from "./PlatformNoticeBanners";

const data = (operator_alerts: { backup: "ok" | "off" | "overdue"; scheduler: "ok" | "silent" }) =>
  ({ announcements: [], spaces: [], operator_alerts });

describe("the operator's own warnings", () => {
  it("says a backup is overdue and the scheduler silent", () => {
    render(<PlatformNoticeBanners data={data({ backup: "overdue", scheduler: "silent" })} />);
    expect(screen.getByText(/No backup has succeeded/)).toBeInTheDocument();
    expect(screen.getByText(/no sign of life/)).toBeInTheDocument();
  });

  it("says backups are off, and nothing on member screens or when all is well", () => {
    render(<PlatformNoticeBanners data={data({ backup: "off", scheduler: "ok" })} />);
    expect(screen.getByText("Automatic backups are off.")).toBeInTheDocument();
    render(<PlatformNoticeBanners data={data({ backup: "overdue", scheduler: "ok" })} surface="member" />);
    render(<PlatformNoticeBanners data={data({ backup: "ok", scheduler: "ok" })} />);
    expect(screen.getAllByRole("region")).toHaveLength(1);
  });
});
