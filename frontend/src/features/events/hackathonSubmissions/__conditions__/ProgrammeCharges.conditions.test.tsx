import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { ProgrammeCharges } from "../ProgrammeCharges";

// UIEB-EP: the project's entry fee and the team charge (leader pays; others read). Mocked at `memberRequest`.
const mocks = vi.hoisted(() => ({ member: vi.fn(), charges: vi.fn(), online: true, down: false, refetch: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api"), memberRequest: mocks.member }));
vi.mock("../../../../lib/tenant", () => ({ useTenant: () => ({ mode: "central", slug: "lab" }),
  useTenantPath: (slug: string) => (part: string) => `/m/${slug}/${part}` }));
vi.mock("../../../../lib/charges", () => ({ useChargesOn: () => mocks.charges() }));
vi.mock("../../../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => mocks.down ? { data: undefined, error: new Error("offline"), refetch: mocks.refetch }
    : { data: { modules: mocks.online ? ["payments"] : [] } },
}));

const scope = { makerspaceId: 7, eventId: 5, teamId: 9, accountId: 3 };
const off = { required: false, amount: null, payment_id: null, status: "not_raised", currency: "inr" };
const fee = (over: object) => ({ required: true, amount: "200.00", payment_id: null, status: "not_raised", currency: "inr", ...over });

function show(data: object, isLeader = true) {
  mocks.member.mockImplementation((path: string) => path.endsWith("charges/") ? Promise.resolve(data) : Promise.resolve({ checkout_url: "" }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter><ProgrammeCharges scope={scope} isLeader={isLeader} /></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => { mocks.member.mockReset(); mocks.charges.mockReset(); mocks.charges.mockReturnValue(true); mocks.online = true; mocks.down = false; });

describe("programme fees by charge state and role", () => {
  it("not raised: the leader can request the entry fee", async () => {
    show({ entry_fee: fee({}), team_charge: off });
    expect(await screen.findByText("Entry fee: ₹200.00")).toBeVisible();
    expect(screen.getByText("Not charged yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Request the entry fee" })).toBeVisible();
  });
  it("a team member cannot raise the fee and is told who pays", async () => {
    show({ entry_fee: fee({}), team_charge: off }, false);
    expect(await screen.findByText("Your team leader pays the entry fee.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request the entry fee" })).toBeNull();
  });
  it("raised: waiting for payment, with a pay button", async () => {
    show({ entry_fee: fee({ status: "pending", payment_id: 11 }), team_charge: off });
    expect(await screen.findByText("Waiting for payment.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Pay entry fee online" })).toBeVisible();
  });
  it("offers the desk path when the rail is off", async () => {
    mocks.online = false;
    show({ entry_fee: fee({ status: "pending", payment_id: 11 }), team_charge: off });
    expect(await screen.findByRole("link", { name: "Payments" })).toHaveAttribute("href", "/m/lab/member/payments");
    expect(screen.queryByRole("button", { name: "Pay entry fee online" })).toBeNull();
  });
  it("offers the desk path if checkout returns an empty link", async () => {
    show({ entry_fee: fee({ status: "pending", payment_id: 11 }), team_charge: off });
    fireEvent.click(await screen.findByRole("button", { name: "Pay entry fee online" }));
    expect(await screen.findByRole("link", { name: "Payments" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay entry fee online" })).toBeNull();
  });
  it("settled (paid online, offline or waived): no action is offered", async () => {
    show({ entry_fee: fee({ status: "waived", payment_id: 11 }), team_charge: off });
    expect(await screen.findByText("Settled.")).toBeVisible();
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("names the stage the fee is due before, and says earlier stages are free", async () => {
    show({ entry_fee: fee({ before_stage: 3 }), team_charge: off });
    expect(await screen.findByText("Due before you submit stage 3; earlier stages are free.")).toBeVisible();
  });
  it("event charges off: the section never shows", async () => {
    mocks.charges.mockReturnValue(false);
    show({ entry_fee: fee({}), team_charge: off });
    await waitFor(() => expect(mocks.member).toHaveBeenCalled());
    expect(screen.queryByText("Fees")).toBeNull();
  });
  it("only the leader pays the team charge: a member sees the once-confirmed note", async () => {
    show({ entry_fee: off, team_charge: fee({ status: "pending", payment_id: 12 }) }, false);
    expect(await screen.findByText("The team is charged once it is confirmed.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay team registration online" })).toBeNull();
  });
});

describe("raising the entry fee", () => {
  it("posts once while in flight, then reloads the charges", async () => {
    const invalidate = show({ entry_fee: fee({}), team_charge: off });
    let finish: (value: unknown) => void = () => undefined;
    mocks.member.mockImplementation((path: string) => path.endsWith("entry-fee/") ? new Promise(resolve => { finish = resolve; }) : Promise.resolve({ entry_fee: fee({}), team_charge: off }));
    fireEvent.click(await screen.findByRole("button", { name: "Request the entry fee" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Request the entry fee" })).toBeDisabled());
    expect(mocks.member.mock.calls.filter(call => String(call[0]).endsWith("entry-fee/"))).toHaveLength(1);
    finish({});
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });
  it("a refusal shows the server's sentence and leaves the fee unraised", async () => {
    show({ entry_fee: fee({}), team_charge: off });
    mocks.member.mockImplementation((path: string) => path.endsWith("entry-fee/")
      ? Promise.reject(new StructuredApiError(409, { detail: "The entry fee is closed for this stage.", code: "fee_closed" }))
      : Promise.resolve({ entry_fee: fee({}), team_charge: off }));
    fireEvent.click(await screen.findByRole("button", { name: "Request the entry fee" }));
    expect(await screen.findByText("The entry fee is closed for this stage.")).toBeVisible();
    expect(screen.getByText("Not charged yet.")).toBeVisible();
  });
});

it("does not send people to the desk while nobody knows how this space takes payments", async () => {
  mocks.down = true;
  show({ entry_fee: fee({ status: "pending", payment_id: 11 }), team_charge: off });
  expect(await screen.findByText(/Couldn't load the ways to pay/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "Payments" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(mocks.refetch).toHaveBeenCalledOnce();
});
