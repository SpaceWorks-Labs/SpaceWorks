import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PasswordStrength } from "./auth/PasswordStrength";
import { SOURCES } from "./machine-sessions/sessionFormat";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

/** UI audit P2-12: user-visible English must pass through Lingui, not sit in plain string constants. */
describe("visible constants go through Lingui", () => {
  it.each([
    ["./donations/MemberGifts.tsx", ['["Received"', '`Receipt ${', '? "Pay it from your payments"']],
    ["./members/MemberAccountProfile.tsx", ['display_name: "Display name"']],
    ["./auth/PasswordStrength.tsx", ['["At least 8 characters"']],
    ["./platformNotices/PlatformNoticeBanners.tsx", ['info: "Announcement"']],
    ["./machine-sessions/sessionFormat.ts", ['member_qr: "Machine QR"']],
    ["./machine-jobs/MemberJobsShell.tsx", ['|| "Your account"']],
    ["./forms/CustomFormBuilder.tsx", ['"Move question "']],
  ])("%s has no raw English literal left", (path, banned) => {
    const source = read(path);
    for (const literal of banned) {
      // `Receipt ${` is only banned when it is NOT inside t`...`.
      if (literal === "`Receipt ${") expect(source).not.toMatch(/(?<!t)`Receipt \$\{/);
      else expect(source).not.toContain(literal);
    }
  });

  it("still renders the English text", () => {
    expect(SOURCES().member_qr).toBe("Machine QR");
    render(<PasswordStrength password="" />);
    expect(screen.getByText("At least 8 characters")).toBeInTheDocument();
  });
});
