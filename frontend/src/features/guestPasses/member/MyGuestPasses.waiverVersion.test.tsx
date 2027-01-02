import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../lib/api";
import { MyGuestPasses } from "./MyGuestPasses";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));

// line-web-02-r2 F14 (P7-F11): acceptance names the waiver version shown; a newer one comes back as 409 `waiver_changed`
// with its text, which replaces the old text and needs a fresh acceptance.
it("sends the displayed version, shows the new text on waiver_changed and accepts that version next", async () => {
  const pass = { id: 21, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
    entitlements: {}, sponsor_name: "", waiver_accepted: false, waiver_required: true, payment_status: null };
  const accepts: unknown[] = [];
  vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.endsWith("/guest-passes")) return { passes: [pass], visits_30d: 1, join_threshold: 3, should_prompt_join: false };
    if (path.endsWith("/guest-passes/invitations")) return [];
    if (path.endsWith("/waiver")) return { has_waiver: true, version: "v2", body: "Wear goggles." };
    accepts.push(JSON.parse(String(options?.body)));
    if (accepts.length === 1) {
      throw new StructuredApiError(409, { code: "waiver_changed", detail: "The waiver changed.",
        waiver: { has_waiver: true, version: "v3", body: "Wear goggles and gloves." } });
    }
    return { ...pass, waiver_accepted: true };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" /></QueryClientProvider>);
  expect(await screen.findByText("Wear goggles.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Accept waiver" }));
  expect(await screen.findByText("Wear goggles and gloves.")).toBeVisible();
  expect(screen.getByRole("region", { name: "Waiver, version v3" })).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent("The waiver changed while you were reading it.");
  fireEvent.click(screen.getByRole("button", { name: "Accept waiver" }));
  await waitFor(() => expect(accepts).toEqual([{ accepted: true, version: "v2" }, { accepted: true, version: "v3" }]));
});
