// line-web-02 round 2, P3-F6: the three add-on route ids accept only positive decimal integers.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { MemberEventAddonRoutes } from "../../features/events/eventAddons/MemberEventAddonRoutes";

vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: vi.fn().mockResolvedValue({ id: 19 }) }));
vi.mock("../../lib/tenant", async original => ({ ...await original<object>(), useTenant: () => ({ mode: "central", loading: false }) }));
vi.mock("../../features/inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({
  data: { makerspace: { id: 2 }, modules: ["events", "event_reimbursements"] } }) }));
vi.mock("../../features/events/programme/ProgrammeAccess", () => ({
  ProgrammeAccess: ({ children }: { children: (user: { id: number }) => React.ReactNode }) => children({ id: 1 }) }));
vi.mock("../../features/events/stagedForms/StageForm", () => ({ StageForm: ({ responseId }: { responseId: number }) => <h1>Response {responseId}</h1> }));

const show = (path: string) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}>
  <MemberEventAddonRoutes /></MemoryRouter></QueryClientProvider>);

it.each(["0", "1e3", "-1"])("P3-F6 rejects event id %s", (id) => {
  show(`/m/lab/member/events/${id}/reimbursement`);
  expect(screen.getByRole("alert")).toHaveTextContent("This event page is unavailable here.");
});
it.each(["0", "1e3", "-1"])("P3-F6 rejects response id %s", (id) => {
  show(`/m/lab/member/events/5/stage-responses/${id}`);
  expect(screen.getByRole("alert")).toHaveTextContent("This event page is unavailable here.");
});
it.each(["0", "1e3", "-1"])("P3-F6 rejects stage form id %s", (id) => {
  show(`/m/lab/member/events/5/stage-forms/${id}`);
  expect(screen.getByRole("alert")).toHaveTextContent("This event page is unavailable here.");
});
it("P3-F6 still renders a valid response id", async () => {
  show("/m/lab/member/events/5/stage-responses/12");
  expect(await screen.findByRole("heading", { name: "Response 12" })).toBeVisible();
});
