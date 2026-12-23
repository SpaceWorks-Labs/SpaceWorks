import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { FeatureCoverage } from "./FeatureCoverage";

const areas = [
  "Inventory & loans", "Stocktake", "Machines & printing", "Events & hackathons", "Bookings",
  "Membership & ID cards", "Notifications", "Reports & analytics", "Money & receipts", "Mobile apps",
  "Connected devices", "Shop", "Donations & sponsors", "Presence & public TV",
  "Accounts, organizations & profiles", "Public pages", "Repairs & maintenance",
  "API access, backup & portability", "Security, privacy & help",
];

afterEach(() => {
  cleanup();
  document.documentElement.removeAttribute("data-theme");
});

describe.each(["light", "dark"])("landing feature coverage in %s mode", theme => {
  it("renders every area with its free or paid note and the optional rail", () => {
    document.documentElement.setAttribute("data-theme", theme);
    render(<FeatureCoverage />);
    const region = screen.getByRole("region", { name: "Every area can run free" });
    expect(within(region).getAllByRole("listitem")).toHaveLength(19);
    for (const area of areas) {
      const item = within(region).getByRole("heading", { level: 4, name: area }).closest("li")!;
      expect(within(item).getByText(/^Works free\./)).toBeVisible();
    }
    expect(within(region).getByText(/Turn off “Track money owed”/)).toHaveTextContent(
      "Online payments are optional: Stripe or Razorpay can be added, and offline payments are recorded with a receipt.");
    for (const setting of ["loan charges", "machine charges", "event charges", "booking charges", "membership charges", "shop sales", "donation and sponsor money"]) {
      expect(within(region).getAllByText(new RegExp(`“Track ${setting}”`)).length).toBeGreaterThan(0);
    }
    // A visitor reads the setting's name, never its internal key (screens-08 F26).
    expect(region.textContent).not.toMatch(/\b(charges|payments|billing)\.[a-z_]+/);
    const shop = within(region).getByRole("heading", { level: 4, name: "Shop" }).closest("li")!;
    expect(within(shop).getByText("Works free. Catalogue and stock need no fee. Selling needs “Track shop sales” switched on; offline cash with a receipt works, online payments are optional.")).toBeVisible();
    expect(within(shop).queryByText(/given away/)).not.toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("data-theme", theme);
    expect(region).not.toHaveAttribute("style");
    expect(region.className).not.toMatch(/border|bg-/);
  });
});
