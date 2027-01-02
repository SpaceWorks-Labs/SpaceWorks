import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../../lib/api";
import { MemberEventAddonRoutes } from "./MemberEventAddonRoutes";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), memberRequest: vi.fn() }));
vi.mock("../../../lib/tenant", async original => ({ ...await original<object>(), useTenant: () => ({ mode: "central", loading: false }) }));
vi.mock("../../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({
  data: { makerspace: { id: 2 }, modules: ["events", "event_reimbursements"] },
}) }));
vi.mock("../programme/ProgrammeAccess", () => ({
  ProgrammeAccess: ({ children }: { children: (user: { id: number }) => React.ReactNode }) => children({ id: 1 }),
}));
vi.mock("../stagedForms/StageForm", () => ({ StageForm: ({ responseId }: { responseId: number }) => <h1>Response {responseId}</h1> }));

const base = "/m/lab/member/events/5";
const show = (path: string) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[base + path]}>
  <MemberEventAddonRoutes />
</MemoryRouter></QueryClientProvider>);

it("resolves the form named in the notice to the owner's response", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ id: 19 });
  show("/stage-forms/9");
  expect(await screen.findByRole("heading", { name: "Response 19" })).toBeVisible();
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/2/events/5/stage-forms/9/context/", { cache: "no-store" });
});

it.each(["request", "claim", "appeal"])("links the %s back to the travel-support overview", async view => {
  vi.mocked(memberRequest).mockResolvedValue({ available: false, request_context: null, allowed_actions: [], programme: {} });
  show(`/reimbursement/${view}`);
  expect(await screen.findByRole("link", { name: "Back to travel support" })).toHaveAttribute("href", `${base}/reimbursement`);
});
