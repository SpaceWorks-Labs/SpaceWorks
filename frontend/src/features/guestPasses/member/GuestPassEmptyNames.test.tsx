import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { BringAGuest } from "./BringAGuest";
import { MyGuestPasses } from "./MyGuestPasses";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));

// The guest and sponsor audiences get "" when the other person has no display name (they never see
// the username), so each place that renders those names must fall back to translated copy.
const wrap = (node: ReactNode) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
};

describe("guest pass names left blank by the server", () => {
  beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

  it("shows Guest for a guest without a display name", async () => {
    vi.mocked(memberRequest).mockResolvedValue([{ id: 8, guest_name: "", pass_date: "2026-11-10", status: "active", items_outstanding: false }]);
    wrap(<BringAGuest makerspaceId={3} />);
    expect(await screen.findByText("Guest")).toBeVisible();
  });

  it("omits the sponsor line when the sponsor has no display name", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path: string) => (path.endsWith("/guest-passes")
      ? { passes: [{ id: 21, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
        entitlements: { borrow: "none", machines: "supervised" }, sponsor_name: "", waiver_accepted: true, waiver_required: false,
        payment_status: null, wallet_platforms: [] }], visits_30d: 1, join_threshold: 3, should_prompt_join: false }
      : {}));
    wrap(<MyGuestPasses makerspaceId={3} paymentsHref="/p" />);
    expect(await screen.findByRole("heading", { name: "My passes" })).toBeVisible();
    expect(screen.queryByText(/Guest of/)).toBeNull();
  });
});
