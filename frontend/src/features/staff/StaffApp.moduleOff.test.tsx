import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { StaffApp } from "./StaffApp";

const { session } = vi.hoisted(() => ({ session: vi.fn() }));
vi.mock("./useConsoleSession", () => ({ useConsoleSession: session }));
vi.mock("./StaffWorkspace", () => ({ StaffWorkspace: () => <nav aria-label="Staff sections">
  <a href="/m/lab/guest-admin/requests">Borrow requests</a>
</nav> }));

it("guest_handover off removes the authenticated front desk", () => {
  const show = (enabled_modules: string[]) => {
    const space = { id: 7, slug: "lab", name: "Lab", enabled_modules };
    session.mockReturnValue({ user: { id: 9, role: "member", has_elevated_authority: true,
      makerspaces: [{ id: 7, actions: ["issue_request", "return_request"] }], staff_roles: [{ makerspace: space }] },
      restoring: false, tenant: { mode: "central" }, selected: 7, routeMakerspaceSlug: "lab",
      makerspaces: { data: [space], isLoading: false },
      activeMakerspace: space, consoleMakerspaces: [space],
    });
    return <MemoryRouter initialEntries={["/m/lab/guest-admin/requests"]}><StaffApp guestOnly /></MemoryRouter>;
  };
  const view = render(show(["staff_admin"]));
  expect(screen.getByText("The front desk is turned off for this makerspace.")).toBeVisible();
  expect(screen.queryAllByRole("link", { name: "Borrow requests" })).toHaveLength(0);
  // screens-01b F16: a dead end with a way out, not a loader that never ends.
  expect(screen.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(screen.getAllByRole("link").length).toBeGreaterThan(0);
  expect(view.container.querySelector("[data-logo-loader], .logo-loader, [aria-busy='true']")).toBeNull();
  view.rerender(show(["staff_admin", "guest_handover"]));
  expect(screen.getByRole("link", { name: "Borrow requests" })).toBeVisible();
});
