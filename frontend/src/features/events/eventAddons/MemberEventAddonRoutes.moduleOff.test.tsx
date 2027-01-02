import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { MemberEventAddonRoutes } from "./MemberEventAddonRoutes";

const { bootstrap } = vi.hoisted(() => ({ bootstrap: vi.fn() }));
vi.mock("../../../lib/tenant", () => ({ useTenant: () => ({ mode: "central", loading: false }) }));
vi.mock("../../inventory/usePublicInventory", () => ({ useTenantBootstrap: bootstrap }));
vi.mock("../programme/ProgrammeAccess", () => ({
  ProgrammeAccess: ({ children }: { children: (user: { id: number }) => React.ReactNode }) => children({ id: 9 }),
}));
vi.mock("../reimbursements", () => ({ Reimbursements: () => <h1>Travel support</h1> }));
vi.mock("../../help/PageHelp", () => ({ PageHelp: () => null }));

it("event_reimbursements off keeps the member travel support deep link closed", () => {
  const show = (modules: string[]) => {
    bootstrap.mockReturnValue({ isLoading: false, data: { makerspace: { id: 7 }, modules } });
    return <MemoryRouter initialEntries={["/m/lab/member/events/3/reimbursement"]}>
      <MemberEventAddonRoutes />
    </MemoryRouter>;
  };
  const view = render(show(["events"]));
  expect(screen.getByRole("alert")).toHaveTextContent("This event page is unavailable here.");
  expect(screen.queryAllByRole("heading", { name: "Travel support" })).toHaveLength(0);
  view.rerender(show(["events", "event_reimbursements"]));
  expect(screen.getByRole("heading", { name: "Travel support" })).toBeVisible();
});
