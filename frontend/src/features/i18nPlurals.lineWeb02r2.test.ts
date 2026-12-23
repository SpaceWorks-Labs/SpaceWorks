import { describe, expect, it } from "vitest";

import { formatList } from "../lib/format";
import { creditLabel } from "./community/labels";
import { formatUsage } from "./deployment/QuotaCard";

/** line-web-02-r2 F7 (P1-F12, P2-F21): counts read through CLDR plurals and lists through Intl.ListFormat. */
describe("plural and list messages", () => {
  it("a single free day is singular", () => {
    expect(creditLabel({ kind: "free_days", amount: "0", days: 1, currency: "usd" })).toBe("1 free day");
    expect(creditLabel({ kind: "free_days", amount: "0", days: 3, currency: "usd" })).toBe("3 free days");
  });

  it("a single recipient is singular and large counts keep the locale grouping", () => {
    expect(formatUsage(1, "recipients")).toBe("1 recipient");
    expect(formatUsage(1234, "recipients")).toBe("1,234 recipients");
  });

  it("lists use the locale's own conjunction and separators", () => {
    expect(formatList(["Ada", "Lin", "Bo"])).toBe("Ada, Lin, and Bo");
    expect(formatList(["cookieAuth", "jwtAuth"], "disjunction")).toBe("cookieAuth or jwtAuth");
  });
});
