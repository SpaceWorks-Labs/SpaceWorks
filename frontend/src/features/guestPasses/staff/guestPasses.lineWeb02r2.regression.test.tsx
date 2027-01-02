import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { GuestPassDesk } from "./GuestPassDesk";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const pass = (id: number, name: string) => ({
  id, kind: "sponsored", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
  holder_id: id, holder_name: name, holder_email: `${name.toLowerCase()}@example.org`, sponsor_id: 2, sponsor_name: "Ada",
  product_id: null, entitlements: { borrow: "on_site", machines: "none" }, waiver_version: null, waiver_accepted_at: null,
  payment_status: null, revoked_at: null, revoked_reason: "", converted_membership_id: null, created_at: "2026-11-10T08:00:00Z",
});

function show() {
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <GuestPassDesk makerspaceId={3} dayPassesOn />
  </QueryClientProvider></MemoryRouter>);
}

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockImplementation((path: string) => {
    if (path.includes("/guest-passes?")) return Promise.resolve({ count: 2, next: null, previous: null, results: [pass(11, "Grace"), pass(12, "Heidi")] });
    if (path.endsWith("/waiver")) return new Promise(() => {});
    return Promise.resolve({});
  });
});

describe("guest passes line-web-02 r2 regressions", () => {
  it("P7-F12 shows the waiver stamp as pending on its own row only", async () => {
    show();
    await screen.findByText("Grace");
    const rows = screen.getAllByRole("listitem");
    const first = rows.find(row => within(row).queryByText("Grace"))!;
    const second = rows.find(row => within(row).queryByText("Heidi"))!;
    fireEvent.click(within(first).getByRole("button", { name: "Waiver accepted at the desk" }));
    expect(await within(first).findByRole("button", { name: /Recording/ })).toBeDisabled();
    expect(within(second).getByRole("button", { name: "Waiver accepted at the desk" })).toBeEnabled();
  });

  it("P7-F13 the footer submit button is tied to the dialog form", async () => {
    show();
    await screen.findByText("Grace");
    fireEvent.click(screen.getByRole("button", { name: "Issue a pass" }));
    const dialog = await screen.findByRole("dialog");
    const submit = within(dialog).getByRole("button", { name: "Issue pass" });
    const form = dialog.querySelector("form")!;
    expect(submit.closest("form")).toBeNull();
    expect(submit).toHaveAttribute("form", form.id);
    fireEvent.change(within(dialog).getByLabelText(/Guest's e-mail or account number/), { target: { value: "new@example.org" } });
    fireEvent.click(submit);
    await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([path, init]) => String(path).includes("/guest-passes") && !String(path).includes("?") && init?.method === "POST")).toBe(true));
  });
});
