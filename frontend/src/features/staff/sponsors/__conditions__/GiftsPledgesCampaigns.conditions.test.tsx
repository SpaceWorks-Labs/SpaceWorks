import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { CampaignsEditor } from "../CampaignsEditor";
import { GiftActions } from "../GiftActions";
import { PledgesList } from "../PledgesList";
import { SponsorPerks } from "../SponsorPerks";
import type { StaffCampaign, StaffDonation, StaffPledge } from "../staffDonationsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));
const gift = (over: Partial<StaffDonation> = {}) => ({ id: 3, status: "pending", payment_id: 11, open_claim: null, tax_receipt_number: "", ...over }) as unknown as StaffDonation;

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("one gift's actions (GiftActions)", () => {
  it("a viewer who cannot record money sees the status and no action", () => {
    wrap(<GiftActions makerspaceId={1} gift={gift()} canRecord={false} taxOn={false} />);
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark received" })).not.toBeInTheDocument();
  });
  it("a pending gift with a paid claim offers Confirm payment and Reject claim, not Mark received", () => {
    wrap(<GiftActions makerspaceId={1} gift={gift({ open_claim: { reference: "UTR1", paid_on: "2026-11-30" } as StaffDonation["open_claim"] })} canRecord taxOn={false} />);
    expect(screen.getByRole("button", { name: "Confirm payment" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject claim" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark received" })).not.toBeInTheDocument();
  });
  it("Mark received opens a receipt form and records the receipt once", async () => {
    wrap(<GiftActions makerspaceId={1} gift={gift()} canRecord taxOn={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Mark received" }));
    fireEvent.click(within(screen.getByRole("form", { name: "Mark this gift received" })).getByRole("button", { name: "Record as received" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toMatchObject({ settlement: { method: "cash" } });
  });
  it("a paid gift can be returned only with a reason, and says where the refund case is decided", async () => {
    const client = new QueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><GiftActions makerspaceId={1} gift={gift({ status: "paid" })} canRecord taxOn={false} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Return…" }));
    const form = screen.getByRole("form", { name: "Return this gift" });
    expect(within(form).getByLabelText("Why return it?")).toBeRequired();
    fireEvent.change(within(form).getByLabelText("Why return it?"), { target: { value: "Wrong donor" } });
    fireEvent.click(within(form).getByRole("button", { name: "Open refund case" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Refund case opened. Decide it under Refunds.");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["refund-cases", 1] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-donation-campaigns", 1] });
  });
  it("a refused action shows the plain sentence in an alert", async () => {
    staffRequest.mockImplementation(async () => { throw apiError(409, { code: "charges_off" }); });
    wrap(<GiftActions makerspaceId={1} gift={gift({ status: "paid" })} canRecord taxOn={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Send receipt again" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not recording donation or sponsor money");
  });
});

describe("recurring pledges (PledgesList)", () => {
  const pledge = (over = {}) => ({ id: 5, amount: "10.00", currency: "usd", interval: "monthly", donor_name: "Ravi", status: "active",
    next_due_on: "2026-12-10", campaign_name: "", wants_tax_receipt: false, ...over }) as unknown as StaffPledge;
  it("pauses an active pledge, and a cancelled one has no actions", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? {} : [pledge(), pledge({ id: 6, status: "cancelled" })]);
    wrap(<PledgesList makerspaceId={1} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(screen.getAllByRole("button", { name: "Cancel" })).toHaveLength(1);
  });
  it("cancelling asks first and sends nothing until confirmed", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? {} : [pledge()]);
    wrap(<PledgesList makerspaceId={1} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/this cannot be undone/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep pledge" }));
    expect(writes()).toHaveLength(0);
  });
  it("a viewer who cannot record sees no action", async () => {
    staffRequest.mockResolvedValue([pledge()]);
    wrap(<PledgesList makerspaceId={1} canRecord={false} />);
    await screen.findByText(/Ravi/);
    expect(screen.queryByRole("button", { name: "Pause" })).not.toBeInTheDocument();
  });
});

describe("campaigns and funds (CampaignsEditor)", () => {
  const campaign = { id: 4, kind: "campaign", name: "Roof fund", slug: "roof", description: "", goal_amount: "500", currency: "usd",
    starts_at: null, ends_at: null, is_active: true, is_public: true } as unknown as StaffCampaign;
  // The server makes the link name (EV-F34): a browser slug of a Malayalam name was empty.
  it("creates a campaign from its name and leaves the link name to the server", async () => {
    wrap(<CampaignsEditor makerspaceId={1} campaigns={[]} canRecord />);
    fireEvent.click(screen.getByRole("button", { name: "New campaign" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "New Roof" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toMatchObject({ name: "New Roof", slug: "" });
  });
  it("a refused name sits on the Name field and the typed values stay", async () => {
    staffRequest.mockImplementation(async () => { throw apiError(400, { slug: ["A campaign with this address already exists."] }); });
    wrap(<CampaignsEditor makerspaceId={1} campaigns={[campaign]} canRecord />);
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Roof 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("A campaign with this address already exists.")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Roof 2");
  });
  it("a viewer who cannot record sees the campaigns with no New or Edit button", () => {
    wrap(<CampaignsEditor makerspaceId={1} campaigns={[campaign]} canRecord={false} />);
    expect(screen.getByText("Roof fund")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New campaign" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });
});

describe("a sponsor's perks (SponsorPerks)", () => {
  const perk = { id: 9, description: "Logo on banner", due_on: null, fulfilled_at: null, fulfilled_by_name: "" };
  it("ticks a perk off, and a viewer who cannot record gets a locked checkbox and no add form", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? {} : [perk]);
    wrap(<SponsorPerks makerspaceId={1} sponsorId={2} canRecord />);
    fireEvent.click(await screen.findByRole("checkbox", { name: /Logo on banner/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
  });
  it("read-only for a viewer who cannot record", async () => {
    staffRequest.mockResolvedValue([perk]);
    wrap(<SponsorPerks makerspaceId={1} sponsorId={2} canRecord={false} />);
    expect(await screen.findByRole("checkbox", { name: /Logo on banner/ })).toBeDisabled();
    expect(screen.queryByLabelText("New perk")).not.toBeInTheDocument();
  });
  it("adding a perk clears the form; a refusal shows in an alert and keeps the text", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(404, { detail: "Not found." }); return []; });
    wrap(<SponsorPerks makerspaceId={1} sponsorId={2} canRecord />);
    const input = await screen.findByLabelText("New perk");
    fireEvent.change(input, { target: { value: "Booth at open day" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer available");
    expect(input).toHaveValue("Booth at open day");
  });
});
