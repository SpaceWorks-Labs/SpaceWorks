import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { GuestPassPolicySettings } from "../../guestPasses/settings/GuestPassPolicySettings";
import { CommunityPolicySettings } from "./CommunityPolicySettings";
import { GuestWaiverSettings } from "./GuestWaiverSettings";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const guestPolicy = { guest_borrowing_mode: "none", guest_machine_mode: "none", sponsored_liability: "guest", walk_in_registration_creates: "guest_pass",
  waiver_required_on_site: false, waiver_gate_without_passes: false, sponsor_min_tenure_days: 0, max_concurrent_guests_per_sponsor: 2,
  sponsor_must_be_present: false, visits_before_join_prompt: 3, hard_visit_cap: null, day_pass_daily_cap: null };
const community = { minors_admitted: false, minors_minimum_age: 13, adult_age: 18, guardian_must_be_present: true, minors_may_borrow: false,
  minors_may_use_machines: false, consent_valid_days: 365, volunteer_minutes_per_credit: 0, volunteer_credit_kind: "discount",
  volunteer_credit_amount: "0.00", volunteer_credit_days: 0, join_followup_enabled: false, join_followup_delay_hours: 24 };
let client: QueryClient;
const mount = (node: React.ReactNode) => render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);

beforeEach(() => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockImplementation(async (path: string, options?: RequestInit) => {
    const base = path.includes("community-policy") ? community : guestPolicy;
    return options?.method === "PATCH" ? { ...base, ...JSON.parse(options.body as string) } : base;
  });
});

// screens-07 F6: the two forms share one cached policy row, and saving either used to refill the other.
it("keeps an unsaved guest pass limit when the visitor waiver is saved", async () => {
  mount(<><GuestPassPolicySettings makerspaceId={3} /><GuestWaiverSettings makerspaceId={3} passesOn /></>);
  fireEvent.change(await screen.findByLabelText("Visit limit"), { target: { value: "7" } });
  fireEvent.click(screen.getByRole("switch", { name: "Require the waiver" }));
  fireEvent.submit(screen.getByRole("switch", { name: "Require the waiver" }).closest("form")!);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "PATCH" })));
  await waitFor(() => expect(screen.getAllByRole("button", { name: "Save changes" })).toHaveLength(1));
  expect(screen.getByLabelText("Visit limit")).toHaveValue(7);
});

it("keeps an unsaved community setting through a refetch", async () => {
  mount(<CommunityPolicySettings makerspaceId={3} flags={{ minors: true, volunteer: false, joinFunnel: false }} />);
  fireEvent.change(await screen.findByLabelText("Adult age"), { target: { value: "20" } });
  vi.mocked(staffRequest).mockResolvedValue({ ...community, minors_admitted: true });
  await client.refetchQueries();
  expect(screen.getByLabelText("Adult age")).toHaveValue(20);
});
