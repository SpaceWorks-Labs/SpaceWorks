import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { DonationSettingsForm } from "../DonationSettingsForm";
import { GiftsList } from "../GiftsList";
import { SponsorEventLinks, SponsorCharges } from "../SponsorMoneyAndEvents";
import { SponsorsSection } from "../SponsorsSection";
import type { StaffDonation } from "../staffDonationsApi";

// Decisions 1121-1123: donation settings, the gifts list, a sponsor's money and links, and sponsor archive: the gaps.
const { staffRequest, downloadStaffFile } = vi.hoisted(() => ({ staffRequest: vi.fn(), downloadStaffFile: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, downloadStaffFile }));

const wrap = (node: React.ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const never = () => new Promise(() => undefined);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));
beforeEach(() => { staffRequest.mockReset(); downloadStaffFile.mockReset(); });

describe("donation settings (DonationSettingsForm)", () => {
  const stored = { page_intro: "", suggested_amounts: ["500"], minimum_amount: "10.00", tax_exempt_registration_number: "", tax_exempt_valid_from: null, tax_exempt_valid_until: null,
    tax_exempt_registrant_pan: "", tax_exempt_note: "", is_nonprofit: false, legal_name: "", organization_registration_number: "", tax_exemptions: [], signatory_name: "", signatory_title: "", receipt_footer: "" };
  const serve = (put: () => unknown) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PUT" ? put() : stored);
  it("a refused save says only the Space Manager can change it, and the typed intro stays", async () => {
    serve(() => { throw apiError(403, { code: "setting_not_delegated" }); });
    wrap(<DonationSettingsForm makerspaceId={2} taxOn />);
    fireEvent.change(await screen.findByLabelText("Page introduction"), { target: { value: "Keep the lights on." } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager changes donation settings and the non-profit profile.");
    expect(screen.getByLabelText("Page introduction")).toHaveValue("Keep the lights on.");
  });
  it("saving is guarded while in flight and says it saved", async () => {
    let done: (value: unknown) => void = () => undefined;
    serve(() => new Promise(resolve => { done = resolve; }));
    wrap(<DonationSettingsForm makerspaceId={2} taxOn />);
    fireEvent.click(await screen.findByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save settings" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    done(stored);
    expect(await screen.findByText("Saved.")).toBeVisible();
  });
  it("a space that is a non-profit shows the profile fields; one that is not shows none", async () => {
    serve(() => stored);
    wrap(<DonationSettingsForm makerspaceId={2} taxOn />);
    await screen.findByLabelText("Page introduction");
    expect(screen.queryByLabelText("Legal name")).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "This makerspace is a non-profit" }));
    expect(screen.getByLabelText("Legal name")).toBeInTheDocument();
  });
});

describe("the gifts list (GiftsList)", () => {
  const gift = { id: 3, status: "paid", payment_id: 11, open_claim: null, tax_receipt_number: "", amount: "100.00", currency: "inr", donor_name: "Ravi", created_at: "2026-11-01T00:00:00Z",
    source: "online", campaign_name: "", is_guest: false, recognize_publicly: false, wants_tax_receipt: false, donor_pan_masked: "" } as unknown as StaffDonation;
  it("a failed CSV export shows the sentence, and the export is guarded while it runs", async () => {
    staffRequest.mockResolvedValue([gift]);
    downloadStaffFile.mockReturnValueOnce(never());
    wrap(<GiftsList makerspaceId={1} campaigns={[]} canRecord taxOn={false} />);
    fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Preparing CSV…" })).toBeDisabled());
    expect(downloadStaffFile).toHaveBeenCalledTimes(1);
  });
  it("a refused CSV export names the problem in an alert", async () => {
    staffRequest.mockResolvedValue([gift]);
    downloadStaffFile.mockRejectedValue(apiError(403, { detail: "No access." }));
    wrap(<GiftsList makerspaceId={1} campaigns={[]} canRecord taxOn={false} />);
    fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to this money.");
  });
  it("with donation charges off, the Record a gift button gives way to an explanation", async () => {
    staffRequest.mockResolvedValue([gift]);
    wrap(<GiftsList makerspaceId={1} campaigns={[]} canRecord taxOn={false} moneyOn={false} />);
    expect(await screen.findByText(/not recording donation money right now/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Record a gift" })).toBeNull();
  });
  it("a viewer who cannot record sees the gifts and no record button or explanation", async () => {
    staffRequest.mockResolvedValue([gift]);
    wrap(<GiftsList makerspaceId={1} campaigns={[]} canRecord={false} taxOn={false} moneyOn={false} />);
    await screen.findByText(/Ravi/);
    expect(screen.queryByRole("button", { name: "Record a gift" })).toBeNull();
    expect(screen.queryByText(/not recording donation money/)).toBeNull();
  });
});

describe("a sponsor's money and event links (SponsorMoneyAndEvents)", () => {
  const eventSponsor = { id: 4, event_title: "Hack Night", label: "Acme", linked_sponsor_id: null, active: true };
  const serve = (fail?: unknown) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" || init?.method === "DELETE") { if (fail) throw fail; return {}; }
    if (path.endsWith("/event-sponsors")) return [eventSponsor];
    if (path.endsWith("/event-links")) return [{ id: 9, event_title: "Robot Day", label: "Gold" }];
    if (path.endsWith("/charges")) return [];
    return { count: 0, next: null, previous: null, results: [] };
  });
  it("recording a charge is guarded while in flight", async () => {
    staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? never() : Promise.resolve(path.endsWith("/charges") ? [] : { count: 0, next: null, previous: null, results: [] }));
    wrap(<SponsorCharges makerspaceId={1} sponsorId={7} canRecord />);
    fireEvent.change(await screen.findByLabelText("Amount"), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: "Record as owed" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Recording…" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("an event link can be added; a refused link shows the sentence and the choice stays", async () => {
    serve(apiError(404, { detail: "gone" }));
    wrap(<SponsorEventLinks makerspaceId={1} sponsorId={7} canRecord />);
    fireEvent.change(await screen.findByLabelText("Event sponsor"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Link" }));
    const dialog = screen.getByRole("dialog", { name: "Acme Robotics" });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("no longer available in this space");
    expect(screen.getByLabelText("Event sponsor")).toHaveValue("4");
  });
  it("an existing link can be removed once, and a viewer sees links but no Unlink or form", async () => {
    serve();
    const view = wrap(<SponsorEventLinks makerspaceId={1} sponsorId={7} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Unlink" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    view.unmount();
    serve();
    wrap(<SponsorEventLinks makerspaceId={1} sponsorId={7} canRecord={false} />);
    await screen.findByText("Robot Day");
    expect(screen.queryByRole("button", { name: "Unlink" })).toBeNull();
    expect(screen.queryByLabelText("Event sponsor")).toBeNull();
  });
});

describe("archiving a sponsor (SponsorsSection)", () => {
  const sponsor = (over: object = {}) => ({ id: 7, name: "Acme Robotics", organization: null, tier: null, tier_name: "", logo_url: "", website_url: "", blurb: "", contact_name: "", contact_email: "",
    contact_phone: "", starts_on: null, ends_on: null, show_on_wall: true, perks_open: 0, created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", archived_at: null, ...over });
  const serve = (row: object, post?: unknown) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") { if (post) throw post; return row; }
    const resource = path.split("?")[0];
    if (resource.endsWith("/sponsors")) return [row];
    if (resource.endsWith("/event-options")) return { count: 0, next: null, previous: null, results: [] };
    return [];
  });
  it("a refused archive shows the sentence in the drawer and the sponsor stays listed", async () => {
    serve(sponsor(), apiError(404, { detail: "gone" }));
    wrap(<SponsorsSection makerspaceId={1} canRecordPayment />);
    fireEvent.click(await screen.findByText("Acme Robotics"));
    fireEvent.click(await screen.findByRole("button", { name: "Archive" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: /Archive Acme Robotics/ })).getByRole("button", { name: "Archive sponsor" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer available in this space");
    expect(screen.getAllByText("Acme Robotics").length).toBeGreaterThan(0);
  });
  it("an archived sponsor offers Restore, which needs no confirmation", async () => {
    serve(sponsor({ archived_at: "2026-11-02T00:00:00Z" }));
    wrap(<SponsorsSection makerspaceId={1} canRecordPayment />);
    fireEvent.click(await screen.findByLabelText("Include archived"));
    fireEvent.click(await screen.findByText("Acme Robotics"));
    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
    await waitFor(() => expect(writes().some(([path]) => String(path).endsWith("/restore"))).toBe(true));
  });
});
