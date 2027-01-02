import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { expectNoA11yViolations } from "../../test/axe";
import { MemberHistoryLinks } from "./MemberHistoryLinks";

describe("own history navigation", () => {
  it.each(["lab", ""])("keeps core money reachable with membership and rail off for slug %s", slug => {
    render(<MemberHistoryLinks slug={slug} modules={[]} features={[]} />);
    const nav = screen.getByRole("navigation", { name: "Your activity history" });
    expect(within(nav).getAllByRole("link")).toHaveLength(1);
    expect(within(nav).getByRole("link", { name: "Payments & receipts" })).toHaveAttribute("href", `${slug ? "/m/lab" : ""}/member/payments`);
    expect(screen.queryByRole("link", { name: "Borrowing history" })).toBeNull();
  });

  it("links every enabled owned history without requiring membership", async () => {
    const { container } = render(<MemberHistoryLinks slug="lab" modules={["request_workflow", "events", "bookings", "shop"]} features={["loans.enabled"]} />);
    for (const [name, path] of [["Borrowing history", "loans/history"], ["Event history", "events/history"],
      ["Booking history", "bookings?period=past"], ["Shop orders", "shop-orders"], ["Payments & receipts", "payments"]]) {
      expect(screen.getByRole("link", { name })).toHaveAttribute("href", `/m/lab/member/${path}`);
    }
    expect(container.textContent).not.toMatch(/token|shipping|sports/i);
    await expectNoA11yViolations(container);
  });

  it("links ticket orders and machine jobs only while their own modules are on (UI audit P2-6)", () => {
    const { rerender } = render(<MemberHistoryLinks slug="lab" modules={["events", "machine_service"]} features={["events.orders"]} />);
    expect(screen.getByRole("link", { name: "Ticket orders" })).toHaveAttribute("href", "/m/lab/member/orders");
    expect(screen.getByRole("link", { name: "Machine jobs" })).toHaveAttribute("href", "/m/lab/member/machine-jobs");
    rerender(<MemberHistoryLinks slug="lab" modules={["events"]} features={[]} />);
    expect(screen.queryByRole("link", { name: "Ticket orders" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Machine jobs" })).toBeNull();
  });

  it("omits borrowing when lending is off while keeping other enabled histories", () => {
    render(<MemberHistoryLinks slug="lab" modules={["request_workflow", "events"]} features={[]} />);
    expect(screen.queryByRole("link", { name: "Borrowing history" })).toBeNull();
    expect(screen.getByRole("link", { name: "Event history" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Shop orders" })).toBeNull();
  });

  it("keeps borrowing history while something is still out and lending is off (decision 2403)", () => {
    render(<MemberHistoryLinks slug="lab" modules={[]} features={[]} holding />);
    expect(screen.getByRole("link", { name: "Borrowing history" })).toHaveAttribute("href", "/m/lab/member/loans/history");
  });

  it("shows application reviews and speaker slots only when the member has such rows", () => {
    const { rerender } = render(<MemberHistoryLinks slug="lab" modules={["events"]} features={[]} />);
    expect(screen.queryByRole("link", { name: "Application reviews" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Speaker slots" })).toBeNull();
    rerender(<MemberHistoryLinks slug="lab" modules={["events"]} features={[]} eventRoles={{ application_review_stages: 2, speaker_slots: 0 }} />);
    expect(screen.getByRole("link", { name: "Application reviews" })).toHaveAttribute("href", "/m/lab/member/application-reviews");
    expect(screen.queryByRole("link", { name: "Speaker slots" })).toBeNull();
    rerender(<MemberHistoryLinks slug="lab" modules={["events"]} features={[]} eventRoles={{ application_review_stages: 0, speaker_slots: 1 }} />);
    expect(screen.getByRole("link", { name: "Speaker slots" })).toHaveAttribute("href", "/m/lab/member/speaker-claim");
    rerender(<MemberHistoryLinks slug="lab" modules={[]} features={[]} eventRoles={{ application_review_stages: 2, speaker_slots: 1 }} />);
    expect(screen.queryByRole("link", { name: "Application reviews" })).toBeNull();
  });
});
