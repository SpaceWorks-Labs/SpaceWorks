// screens-05-r2 F14: states that were fixed in the first round without a test of their own.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { TenantProvider } from "../../lib/tenant";
import { PublicVolunteerCards } from "./contributions/PublicVolunteerCards";
import { RoleApplicationForm, type RoleFormBridge } from "./contributions/RoleApplicationForm";
import type { Posting, RoleApplication, RoleFormValue } from "./contributions/types";
import { EventProgrammePage } from "./programme/EventProgrammePage";

const mocks = vi.hoisted(() => ({ publicRequest: vi.fn(), admission: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), publicV1Request: mocks.publicRequest }));
vi.mock("./hackathonAdmission/useAdmission", () => ({ useAdmission: mocks.admission }));
vi.mock("./programme/ProgrammeAccess", () => ({ ProgrammeAccess: ({ children }: { children: (user: { id: number }) => React.ReactNode }) => children({ id: 4 }) }));
vi.mock("./contributions/RoleOwnerActions", () => ({ RoleOwnerActions: () => null }));
beforeEach(() => { vi.clearAllMocks(); });

const show = (ui: React.ReactElement, path = "/") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[path]}><TenantProvider>{ui}</TenantProvider></MemoryRouter></QueryClientProvider>);

it("a role application says that the waiver is missing (F22)", async () => {
  const bridge: RoleFormBridge = { render: () => null, savedDetailsStatus: () => null,
    prefill: async () => ({ answers: {}, derivations: {}, save_choices: {} }) as unknown as RoleFormValue };
  show(<RoleApplicationForm scope={{ accountId: 4, makerspaceId: 2, eventId: 3 } as never} bridge={bridge} onSaved={() => {}}
    posting={{ id: 5, title: "Mentor", description: "", host_waiver: { id: 1, version: "v1", acceptance_required: true } } as unknown as Posting}
    application={{ id: 9, version: 2, state: "draft", allowed_actions: ["edit"] } as unknown as RoleApplication} />);
  const submit = await screen.findByRole("button", { name: "Submit application" });
  expect(submit).toHaveAttribute("aria-disabled", "true");
  expect(submit).toHaveAccessibleDescription("Accept the waiver first.");
});

it("an account that may not enter gets a way back to the event (F29)", () => {
  mocks.admission.mockReturnValue({ application: undefined, context: { error: null, data: {
    makerspace: { id: 2, slug: "lab" }, event: { id: 3 }, eligibility: { eligible: false }, routes: {}, programme: { kind: "ordinary", capabilities: {} } } } });
  show(<Routes><Route path="/m/:slug/events/:publicToken/programme/*" element={<EventProgrammePage />} /></Routes>, "/m/lab/events/tok/programme/application");
  expect(screen.getByRole("link", { name: "Back to the event" })).toHaveAttribute("href", "/m/lab/events/tok");
});

it("volunteer cards that failed to load offer another try (F31)", async () => {
  mocks.publicRequest.mockRejectedValue(new StructuredApiError(500, { detail: "Broken" }));
  show(<PublicVolunteerCards publicToken="tok" onApply={() => {}} />);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
});
