import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Product } from "../../types/inventory";
import { ExpectedBack, formatExpectedBack } from "./ExpectedBack";
import { WaitlistJoin } from "./WaitlistJoin";

const { member, token } = vi.hoisted(() => ({ member: vi.fn(), token: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: member, staffRequest: vi.fn(), getAccessToken: token }));

const out: Product = { id: 4, name: "Drill", description: "", availability: { mode: "status_only", label: "Unavailable" }, expected_back_on: "2026-11-14" };

beforeEach(() => { member.mockReset(); token.mockReset(); token.mockReturnValue("member-token"); });

function renderJoin(product: Product = out, features = ["loans.waitlist"]) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <WaitlistJoin makerspaceId={7} product={product} features={features} /></QueryClientProvider>);
}

it("shows Back around <date> only for an item that is out", () => {
  const { rerender } = render(<ExpectedBack product={out} />);
  expect(screen.getByText(/Back around/)).toHaveTextContent(formatExpectedBack("2026-11-14"));
  expect(screen.getByText(/Back around/).querySelector("time")).toHaveAttribute("datetime", "2026-11-14");
  rerender(<ExpectedBack product={{ ...out, availability: { mode: "status_only", label: "Available" } }} />);
  expect(screen.queryByText(/Back around/)).not.toBeInTheDocument();
  rerender(<ExpectedBack product={{ ...out, expected_back_on: null }} />);
  expect(screen.queryByText(/Back around/)).not.toBeInTheDocument();
});

const place = { id: 1, product: 4, product_name: "Drill", quantity: 1, status: "waiting", position: 3, offered_at: null, offer_expires_at: null, created_at: "" };
const list = "/member/makerspaces/7/waitlist";
/** The server's list of my places, with join and leave changing it. */
function serve(start: unknown[] = [], refuse?: Error) {
  let mine = start;
  member.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method !== "POST") return mine;
    if (refuse) throw refuse;
    if (path.endsWith("/leave")) { mine = []; return { ...place, status: "left" }; }
    mine = [place];
    return place;
  });
}

it("joins the waitlist for a signed-in member and says where they are in line", async () => {
  serve();
  renderJoin();
  fireEvent.click(await screen.findByRole("button", { name: "Join the waitlist" }));
  await waitFor(() => expect(member).toHaveBeenCalledWith(list, { method: "POST", body: JSON.stringify({ product_id: 4, quantity: 1 }) }));
  expect(await screen.findByRole("status")).toHaveTextContent("You're number 3 in line for Drill.");
});

it("shows a place taken earlier and lets the member leave it (screens-09 F18)", async () => {
  serve([place]);
  renderJoin();
  expect(await screen.findByText(/You're number 3 in line for Drill\./)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Join the waitlist" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Leave waitlist" }));
  expect(member).toHaveBeenCalledTimes(1);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Leave waitlist" }));
  await waitFor(() => expect(member).toHaveBeenCalledWith(`${list}/1/leave`, { method: "POST", body: "{}" }));
  expect(await screen.findByRole("button", { name: "Join the waitlist" })).toBeEnabled();
});

it("shows the server's 'request it instead' refusal", async () => {
  serve([], new Error("This item is available now; request it instead."));
  renderJoin();
  fireEvent.click(await screen.findByRole("button", { name: "Join the waitlist" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("request it instead");
});

it("offers sign-in to someone signed out, only where the space has member accounts (screens-09 F18)", () => {
  token.mockReturnValue(null);
  const { unmount } = render(<QueryClientProvider client={new QueryClient()}>
    <WaitlistJoin makerspaceId={7} makerspaceSlug="lab" signIn product={out} features={["loans.waitlist"]} /></QueryClientProvider>);
  expect(screen.getByRole("link", { name: "Sign in to join the waitlist" }).getAttribute("href")).toMatch(/^\/m\/lab\/member\?next=/);
  expect(member).not.toHaveBeenCalled();
  unmount();
  renderJoin();
  expect(screen.queryByRole("link", { name: "Sign in to join the waitlist" })).toBeNull();
});

it("stays hidden when switched off or the item is available", () => {
  renderJoin(out, []);
  renderJoin({ ...out, availability: { mode: "status_only", label: "Limited" } });
  expect(screen.queryByRole("button", { name: "Join the waitlist" })).not.toBeInTheDocument();
  expect(member).not.toHaveBeenCalled();
});
