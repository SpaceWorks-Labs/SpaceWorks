import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { getStaffAccess } from "../staff/staffAccess";
import { articleVisible, ANONYMOUS_READER } from "./helpAudience";
import { helpArticle } from "./helpContent";
import { StaffScreenHelp } from "./HelpLink";

const makerspace = { slug: "tinkerspace", enabled_features: ["platform.help_centre"] };

describe("Help for the Requests hub", () => {
  it("opens the guide for the unified queue from the Requests hub", () => {
    render(<StaffScreenHelp tab="decisions" makerspace={makerspace} />);
    const link = screen.getByRole("link", { name: "Help for this page (opens in a new tab)" });
    expect(link).toHaveAttribute("href", "/m/tinkerspace/help/space-manager/requests-page");
    expect(link).toHaveAttribute("target", "_blank");
  });

  it.each([
    ["accept_request", true],
    ["return_request", true],
    ["manage_bookings", true],
    ["manage_donations", true],
    ["manage_makerspace", true],
    ["view_inventory", false],
  ] as const)("matches Requests access for a staff reader with %s", (action, visible) => {
    const article = helpArticle("space-manager/requests-page");
    expect(article).toBeDefined();
    if (!article) throw new Error("Missing Requests hub help");

    const reader = { ...ANONYMOUS_READER, signedIn: true, actions: new Set<string>([action]) };
    expect(getStaffAccess([action], false, false).allowedTabs.includes("decisions")).toBe(visible);
    expect(articleVisible(article, reader)).toBe(visible);
    expect(articleVisible(article, ANONYMOUS_READER)).toBe(false);
  });
});
