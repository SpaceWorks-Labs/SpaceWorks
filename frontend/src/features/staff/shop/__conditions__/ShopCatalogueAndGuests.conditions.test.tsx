import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { GuestPaidClaim } from "../../../donations/GuestPaidClaim";
import { emptyGuest, GuestIdentityFields, type GuestIdentity } from "../../../shop/GuestIdentityFields";
import { shopAccess } from "../shopAccess";
import { ShopCatalogue } from "../ShopCatalogue";

const { staffRequest, tenantPublicRequest } = vi.hoisted(() => ({ staffRequest: vi.fn(), tenantPublicRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, tenantPublicRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const manage = shopAccess([], true, {});
const product = (id: number, name: string) => ({ id, name, kind: "other", is_public: true, is_active: true, variants: [{ price: "5", available: 3, is_active: true, archived_at: "" }] });
const deletes = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "DELETE");

beforeEach(() => { staffRequest.mockReset(); tenantPublicRequest.mockReset(); });

describe("shop catalogue (ShopCatalogue)", () => {
  const serve = (rows = [product(1, "Filament")]) => staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? undefined : { count: rows.length, next: null, results: rows });
  it("counts available units only on active, unarchived variants", async () => {
    serve([{ ...product(1, "Filament"), variants: [
      { price: "5", available: 2, is_active: true, archived_at: "" },
      { price: "5", available: 5, is_active: true, archived_at: "2026-11-01" },
      { price: "5", available: 3, is_active: false, archived_at: "" },
    ] }]);
    wrap(<ShopCatalogue makerspaceId={1} access={manage} />);
    expect(await screen.findByText(/2 available/)).toBeVisible();
  });
  it("archiving asks first, says history is kept, and sends nothing until confirmed", async () => {
    serve();
    wrap(<ShopCatalogue makerspaceId={1} access={manage} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Filament" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Past orders, receipts and stock history keep it/)).toBeInTheDocument();
    expect(deletes()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Archive product" }));
    await waitFor(() => expect(deletes()).toHaveLength(1));
    expect(String(deletes()[0][0])).toMatch(/products\/1\/$/);
  });
  it("a refused archive shows the plain sentence above the list and the product stays", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => {
      if (init?.method === "DELETE") throw apiError(409, { code: "bundle_in_use" });
      return { count: 1, next: null, results: [product(1, "Filament")] };
    });
    wrap(<ShopCatalogue makerspaceId={1} access={manage} />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Filament" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Archive product" }));
    expect(await screen.findByText(/took this kit's parts/)).toBeInTheDocument();
    expect(screen.getByText("Filament")).toBeInTheDocument();
  });
  it("an empty catalogue offers the first product; the Archived tab has no Archive button", async () => {
    serve([]);
    wrap(<ShopCatalogue makerspaceId={1} access={manage} />);
    expect(await screen.findByText("No products yet. Add the first thing you sell.")).toBeInTheDocument();
    serve([product(2, "Old kit")]);
    fireEvent.click(screen.getByRole("tab", { name: "Archived" }));
    expect(await screen.findByText("Old kit")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive Old kit" })).not.toBeInTheDocument();
  });
});

describe("guest checkout identity (GuestIdentityFields)", () => {
  function Harness() {
    const [value, setValue] = useState<GuestIdentity>(emptyGuest);
    return <GuestIdentityFields slug="lab" value={value} onChange={setValue} onSignIn={vi.fn()} />;
  }
  it("the code box appears only after a code was emailed, and the button is off until the email has an @", async () => {
    tenantPublicRequest.mockResolvedValue({});
    wrap(<Harness />);
    const send = screen.getByRole("button", { name: "Email me a code" });
    expect(send).toBeDisabled();
    expect(screen.queryByLabelText("Code from the email")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.click(send);
    expect(await screen.findByLabelText("Code from the email")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Code sent to a@b.co");
  });
  it("changing the email after sending clears the code and the sent notice", async () => {
    tenantPublicRequest.mockResolvedValue({});
    wrap(<Harness />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "123456" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "c@d.co" } });
    expect(screen.queryByLabelText("Code from the email")).not.toBeInTheDocument();
  });
  it("a refused code request shows in an alert and no code box", async () => {
    tenantPublicRequest.mockImplementation(async () => { throw apiError(429, { detail: "Too many tries." }); });
    wrap(<Harness />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByLabelText("Code from the email")).not.toBeInTheDocument();
  });
});

describe("guest says they paid (GuestPaidClaim)", () => {
  it("sends the reference and date once, then thanks them instead of the form", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: 1, status: "pending" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const onClaimed = vi.fn();
    wrap(<GuestPaidClaim token="tok" onClaimed={onClaimed} />);
    fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR99" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    // line-web-02-r7 F1: the status node is mounted (empty) before the claim, so wait for its text, not for the node.
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("The space will confirm your payment"));
    expect(onClaimed).toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
  it("a refusal shows in an alert and the form stays with the typed reference", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "That date is in the future." }), { status: 400 })));
    wrap(<GuestPaidClaim token="tok" />);
    fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR99" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByLabelText("Transaction reference (UTR)")).toHaveValue("UTR99");
    vi.unstubAllGlobals();
  });
});
