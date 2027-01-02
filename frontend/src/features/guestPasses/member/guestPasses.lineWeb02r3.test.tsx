/** Line-web-02-r3 F9 (member guest-pass lists page) and F11 (one pending accept disables only its own card). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";

import { memberRequest } from "../../../lib/api";
import { BringAGuest } from "./BringAGuest";
import { MyGuestPasses } from "./MyGuestPasses";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));
afterEach(() => vi.mocked(memberRequest).mockReset());

const pass = (id: number) => ({ id, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
  entitlements: {}, sponsor_name: "", waiver_accepted: false, waiver_required: true, payment_status: null });
const mount = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

it("keeps the second pass's waiver button usable while the first accept is pending", async () => {
  vi.mocked(memberRequest).mockImplementation(async (path: string) => {
    if (path.endsWith("/guest-passes")) return { count: 2, next: null, previous: null, results: [pass(1), pass(2)], passes: [pass(1), pass(2)],
      visits_30d: 1, join_threshold: 3, should_prompt_join: false };
    if (path.endsWith("/waiver")) return { has_waiver: true, version: "v1", body: "Wear goggles." };
    return new Promise(() => {}); // the first accept never answers
  });
  mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
  await waitFor(() => expect(screen.getAllByText("Wear goggles.")).toHaveLength(2));
  await waitFor(() => screen.getAllByRole("button", { name: "Accept waiver" }).forEach(button => expect(button).toBeEnabled()));
  const [first, second] = screen.getAllByRole("listitem");
  fireEvent.click(within(first).getByRole("button", { name: "Accept waiver" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/guest-passes/1/accept-waiver", expect.anything()));
  expect(await within(first).findByRole("button", { name: /Saving…/ })).toBeDisabled();
  expect(within(second).getByRole("button", { name: "Accept waiver" })).toBeEnabled();
});

it("pages the holder's passes and shows page 2 rows", async () => {
  vi.mocked(memberRequest).mockImplementation(async (path: string) => {
    if (path.endsWith("/waiver")) return { has_waiver: true, version: "v1", body: "Wear goggles." };
    const second = path.endsWith("?page=2");
    const rows = second ? [{ ...pass(99), kind: "event" }] : Array.from({ length: 24 }, (_, index) => pass(index + 1));
    return { count: 25, next: second ? null : "/next", previous: second ? "/prev" : null, results: rows, passes: rows,
      visits_30d: 1, join_threshold: 3, should_prompt_join: false };
  });
  mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
  await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(24));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(1));
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/guest-passes?page=2");
});

it("pages the sponsor's guests and shows page 2 rows", async () => {
  const guest = (id: number) => ({ id, guest_name: `Guest ${id}`, pass_date: "2026-11-10", status: "expired", items_outstanding: false });
  vi.mocked(memberRequest).mockImplementation(async (path: string) => {
    if (path.includes("/guest-passes/sponsored?page=2")) return { count: 25, next: null, previous: "/p", results: [guest(25)] };
    if (path.includes("/guest-passes/sponsored?page=1")) return { count: 25, next: "/n", previous: null,
      results: Array.from({ length: 24 }, (_, index) => guest(index + 1)) };
    return { guest_passes: null };
  });
  mount(<BringAGuest makerspaceId={3} />);
  expect(await screen.findByText("Guest 1")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByText("Guest 25")).toBeVisible();
  expect(screen.queryByText("Guest 1")).toBeNull();
});
