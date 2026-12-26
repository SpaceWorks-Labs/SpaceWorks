/** aud-webperf F1-F3: code that a surface does not draw stays out of what it downloads first. */
import { describe, expect, it } from "vitest";
import { staticImports } from "./staticImports";

describe("static import graph", () => {
  it("keeps the card designer out of the staff console until a card page is opened", () => {
    const files = staticImports("features/staff/StaffApp.tsx");
    expect(files.length).toBeGreaterThan(50);
    expect(files.filter((file) => file.startsWith("components/card-designer/"))).toEqual([]);
  });

  it("keeps the kiosk desk, the scanner and the request panel out of every page's first load", () => {
    const files = staticImports("startApp.tsx");
    expect(files).toContain("AppRoutes.tsx");
    for (const file of ["features/kiosk/ScannerPage.tsx", "features/kiosk/PublicDeskKioskPage.tsx",
      "features/inventory/PublicRequestPanel.tsx"]) expect(files).not.toContain(file);
  });

  it("keeps the sign-in showcase in its own chunk", () => {
    for (const entry of ["features/members/MemberArea.tsx", "features/staff/StaffApp.tsx"]) {
      expect(staticImports(entry)).not.toContain("features/auth/AuthShowcase.tsx");
    }
  });

  it("loads the member hub's other sections only when they are opened", () => {
    const files = staticImports("features/members/MemberArea.tsx");
    expect(files).toContain("features/members/memberPanels.tsx");
    for (const file of ["features/members/PartnerEvents.tsx", "features/members/MemberProfilePanel.tsx",
      "features/profile/edit/GlobalProfileEditor.tsx", "features/bookings/MyBookings.tsx"]) expect(files).not.toContain(file);
  });

  it("starts the app after the language, so no label is fixed in English for a German reader", () => {
    expect(staticImports("main.tsx").filter((file) => /\.tsx?$/.test(file)).sort())
      .toEqual(["generated/locales.ts", "lib/i18n.ts", "lib/safeStorage.ts", "lib/startProblem.ts", "main.tsx"]);
  });
});
