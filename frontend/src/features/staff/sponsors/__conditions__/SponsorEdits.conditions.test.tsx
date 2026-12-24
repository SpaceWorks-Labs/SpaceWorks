import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { DeskGiftForm } from "../DeskGiftForm";
import { SponsorForm } from "../SponsorForm";
import { TiersEditor } from "../TiersEditor";
import type { Sponsor, Tier } from "../staffSponsorsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST" || init?.method === "PATCH");
const tier = { id: 2, name: "Gold", rank: 1, amount: "500", currency: "usd", description: "" } as unknown as Tier;
const sponsor = { id: 8, name: "Acme", tier: 2, website_url: "", blurb: "", contact_name: "", contact_email: "", contact_phone: "",
  starts_on: null, ends_on: null, show_on_wall: true } as unknown as Sponsor;

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("add or edit a sponsor (SponsorForm)", () => {
  it("a new sponsor posts the form and closes; an existing one PATCHes its own id", async () => {
    const onClose = vi.fn();
    wrap(<SponsorForm makerspaceId={1} tiers={[tier]} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Beta Ltd" } });
    fireEvent.click(screen.getByRole("button", { name: "Add sponsor" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(staffRequest.mock.calls[0][1].method).toBe("POST");
    staffRequest.mockClear();
    const onClose2 = vi.fn();
    wrap(<SponsorForm makerspaceId={1} sponsor={sponsor} tiers={[tier]} onClose={onClose2} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    await waitFor(() => expect(onClose2).toHaveBeenCalled());
    expect(String(staffRequest.mock.calls[0][0])).toMatch(/\/8$/);
  });
  it("a refused website sits on the Website field, keeps every typed value, and the form stays open", async () => {
    staffRequest.mockRejectedValue(apiError(400, { website_url: ["Enter a valid URL."] }));
    const onClose = vi.fn();
    wrap(<SponsorForm makerspaceId={1} tiers={[tier]} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Beta Ltd" } });
    fireEvent.click(screen.getByRole("button", { name: "Add sponsor" }));
    expect(await screen.findByText("Enter a valid URL.")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Beta Ltd");
    expect(onClose).not.toHaveBeenCalled();
  });
  it("a refusal with no field (charges off) shows the plain sentence in an alert", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "charges_off", detail: "off" }));
    wrap(<SponsorForm makerspaceId={1} tiers={[tier]} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Beta Ltd" } });
    fireEvent.click(screen.getByRole("button", { name: "Add sponsor" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not recording donation or sponsor money");
  });
});

describe("record a gift received in person (DeskGiftForm)", () => {
  it("posts the gift with its offline receipt and closes", async () => {
    const onClose = vi.fn();
    wrap(<DeskGiftForm makerspaceId={1} campaigns={[]} taxOn={false} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "25.00" } });
    fireEvent.change(screen.getByLabelText("Giver's name"), { target: { value: "Ravi" } });
    fireEvent.click(screen.getByRole("button", { name: "Record gift" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    const body = JSON.parse(String(writes()[0][1].body));
    expect(body).toMatchObject({ amount: "25.00", donor_name: "Ravi", settlement: { method: "cash" } });
  });
  it("a refused amount sits on the Amount field and the typed name is kept", async () => {
    staffRequest.mockRejectedValue(apiError(400, { amount: ["Ensure this value is greater than 0."] }));
    wrap(<DeskGiftForm makerspaceId={1} campaigns={[]} taxOn={false} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "25.00" } });
    fireEvent.change(screen.getByLabelText("Giver's name"), { target: { value: "Ravi" } });
    fireEvent.click(screen.getByRole("button", { name: "Record gift" }));
    expect(await screen.findByText("Ensure this value is greater than 0.")).toBeInTheDocument();
    expect(screen.getByLabelText("Giver's name")).toHaveValue("Ravi");
  });
  it("the tax-receipt fields appear only when a tax receipt is asked for, and only where tax is on", () => {
    wrap(<DeskGiftForm makerspaceId={1} campaigns={[]} taxOn onClose={vi.fn()} />);
    expect(screen.queryByLabelText(/PAN/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Issue a tax receipt" }));
    expect(screen.getByLabelText(/PAN/)).toBeInTheDocument();
  });
});

describe("tiers and perks (TiersEditor)", () => {
  const serve = () => staffRequest.mockImplementation(async (path: string) => String(path).endsWith("/tiers") ? [tier] : String(path).includes("perks") ? [] : {});
  it("a viewer who cannot record money sees the tiers but no add forms", async () => {
    serve();
    wrap(<TiersEditor makerspaceId={1} canRecord={false} />);
    expect(await screen.findByText("Gold")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "New tier" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add tier" })).not.toBeInTheDocument();
  });
  it("adds a tier, clears the form after, and shows a refusal in an alert without clearing", async () => {
    serve();
    wrap(<TiersEditor makerspaceId={1} canRecord />);
    await screen.findByText("Gold");
    const name = screen.getByLabelText("New tier", { selector: "input" });
    fireEvent.change(name, { target: { value: "Silver" } });
    fireEvent.click(screen.getByRole("button", { name: "Add tier" }));
    await waitFor(() => expect(name).toHaveValue(""));
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(409, { code: "charges_off" }); return []; });
    fireEvent.change(name, { target: { value: "Bronze" } });
    fireEvent.click(screen.getByRole("button", { name: "Add tier" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not recording donation or sponsor money");
    expect(name).toHaveValue("Bronze");
  });
  it("corrects a tier that exists, with its description (screens-03 F22)", async () => {
    serve();
    wrap(<TiersEditor makerspaceId={1} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Gold" }));
    expect(screen.getByLabelText("Tier name")).toHaveValue("Gold");
    fireEvent.change(screen.getByLabelText("Description (optional)"), { target: { value: "Logo on the wall" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tier" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(String(writes()[0][0])).toMatch(/\/sponsors\/tiers\/2$/);
    expect(writes()[0][1].method).toBe("PATCH");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ name: "Gold", rank: 1, amount: "500", description: "Logo on the wall" });
  });
  it("perks that failed to load are not called an empty tier (screens-03 F22)", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (String(path).includes("perks")) throw apiError(503, { detail: "Service unavailable" }); return [tier]; });
    wrap(<TiersEditor makerspaceId={1} canRecord={false} />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("No perks in this tier yet.")).not.toBeInTheDocument();
  });
});
