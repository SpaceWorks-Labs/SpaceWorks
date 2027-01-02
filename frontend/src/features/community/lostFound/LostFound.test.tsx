import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest, StructuredApiError } from "../../../lib/api";
import type { MemberItem, StaffItem } from "./api";
import { LostFoundDesk } from "./LostFoundDesk";
import { MemberLostFound } from "./MemberLostFound";

vi.mock("../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const wrap = (node: ReactNode) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client };
};
const memberItem = (over: Partial<MemberItem> = {}): MemberItem => ({ id: 1, description: "Blue hoodie", found_on: "2026-11-18",
  found_location: "Workshop bench", claim_pending: false, my_claim_pending: false, ...over });
const staffItem = (over: Partial<StaffItem> = {}): StaffItem => ({ id: 1, description: "Blue hoodie", details: "", found_on: "2026-11-18",
  found_location: "Workshop bench", status: "found", claim_requested_by: null, claim_requested_by_name: "", claim_requested_at: null, claim_note: "",
  claimed_by: null, claimed_by_label: "", claimed_at: null, disposed_at: null, disposal_note: "", created_at: "2026-11-18T09:00:00Z", ...over });

beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); });

describe("MemberLostFound", () => {
  it("raises a claim request with a note", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "POST" ? memberItem({ my_claim_pending: true }) : { count: 1, results: [memberItem()] });
    wrap(<MemberLostFound makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "This is mine: Blue hoodie" }));
    fireEvent.change(screen.getByLabelText("How can staff tell it is yours? (optional)"), { target: { value: "My name is inside" } });
    fireEvent.click(screen.getByRole("button", { name: "Send request" }));
    await waitFor(() => {
      const call = vi.mocked(memberRequest).mock.calls.find(([, init]) => init?.method === "POST");
      expect(call?.[0]).toBe("/member/makerspaces/3/lost-found/1/claim-request");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ note: "My name is inside" });
    });
  });

  it("shows pending states instead of the claim button", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ count: 2, results: [memberItem({ my_claim_pending: true, claim_pending: true }), memberItem({ id: 2, description: "Odd glove", claim_pending: true })] });
    wrap(<MemberLostFound makerspaceId={3} />);
    expect(await screen.findByText("You asked for this")).toBeVisible();
    expect(screen.getByText("Someone has asked for this")).toBeVisible();
    expect(screen.queryByRole("button", { name: /This is mine/ })).toBeNull();
  });

  it("renders nothing when off or empty, and retries a transient failure", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }));
    const off = wrap(<MemberLostFound makerspaceId={3} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(off.container).toBeEmptyDOMElement();
    vi.mocked(memberRequest).mockReset().mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable", detail: "Down" }));
    wrap(<MemberLostFound makerspaceId={4} />);
    expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
  });
});

describe("LostFoundDesk", () => {
  it("logs an item", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "POST" ? staffItem() : { count: 0, results: [] });
    wrap(<LostFoundDesk makerspaceId={3} />);
    fireEvent.change(await screen.findByLabelText("What was found"), { target: { value: "Blue hoodie" } });
    fireEvent.click(screen.getByRole("button", { name: "Log item" }));
    await waitFor(() => {
      const call = vi.mocked(staffRequest).mock.calls.find(([, init]) => init?.method === "POST");
      expect(call?.[0]).toBe("/admin/makerspaces/3/lost-found");
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({ description: "Blue hoodie" });
    });
  });

  it("hands an item to the member who asked, to a named visitor, or disposes of it", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? staffItem({ status: "claimed" })
      : { count: 2, results: [staffItem({ claim_requested_by: 7, claim_requested_by_name: "Sam Young", claim_note: "Has my name" }), staffItem({ id: 2, description: "Odd glove" })] });
    wrap(<LostFoundDesk makerspaceId={3} />);
    expect(await screen.findByText(/Sam Young asked for this: Has my name/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Hand over to Sam Young: Blue hoodie" }));
    const handover = await screen.findByRole("dialog", { name: "Blue hoodie" });
    fireEvent.click(within(handover).getByRole("button", { name: "Hand over" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/lost-found/1/claim", expect.objectContaining({ method: "POST", body: "{}" })));
    await waitFor(() => expect(handover).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Hand over to someone else: Odd glove" }));
    fireEvent.change(screen.getByLabelText("Collected by (name)"), { target: { value: "A visitor" } });
    fireEvent.click(screen.getByRole("button", { name: "Hand over" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/lost-found/2/claim", expect.objectContaining({ body: JSON.stringify({ claimed_by_name: "A visitor" }) })));
    fireEvent.click(await waitFor(() => {
      const dispose = screen.getByRole("button", { name: "Dispose of Odd glove" });
      expect(dispose).toBeEnabled(); expect(dispose).not.toHaveAttribute("aria-disabled");
      return dispose;
    }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Odd glove" })).getByRole("button", { name: "Dispose" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/lost-found/2/dispose", expect.objectContaining({ method: "POST" })));
  });

  // screens-07 F8: every member saw the details that the claim form asks an owner to prove.
  it("tells staff which text members see, and shows them the identifying details", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ count: 1, results: [staffItem({ description: "Phone", details: "Cracked corner" })] });
    wrap(<LostFoundDesk makerspaceId={3} />);
    expect(await screen.findByText("Only staff see this: Cracked corner")).toBeVisible();
    expect(screen.getByLabelText("What was found")).toHaveAccessibleDescription(/^Members see this\./);
    expect(screen.getByLabelText("Identifying details (optional)")).toHaveAccessibleDescription(/^Only staff see this\./);
  });

  it("names the waiting claimant before disposing, and records what happened to the item", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? staffItem({ status: "disposed" })
      : { count: 1, results: [staffItem({ claim_requested_by: 7, claim_requested_by_name: "Sam Young", claim_pending: true })] });
    wrap(<LostFoundDesk makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Dispose of Blue hoodie" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Blue hoodie" }));
    expect(dialog.getByText(/^Sam Young has asked for this item/)).toBeVisible();
    fireEvent.change(dialog.getByLabelText("What happened to it (optional)"), { target: { value: "Given to charity" } });
    fireEvent.click(dialog.getByRole("button", { name: "Dispose" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/lost-found/1/dispose",
      { method: "POST", body: JSON.stringify({ note: "Given to charity" }) }));
  });

  it("offers no actions on a finished item and shows the server refusal", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new StructuredApiError(400, { code: "invalid", detail: "This item has already been claimed." });
      return { count: 2, results: [staffItem({ status: "claimed", claimed_by_label: "A visitor" }), staffItem({ id: 2, description: "Odd glove" })] };
    });
    const { client } = wrap(<LostFoundDesk makerspaceId={3} />);
    expect(await screen.findByText("Handed to A visitor")).toBeVisible();
    expect(screen.getAllByRole("button", { name: /^Dispose of/ })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Dispose of Odd glove" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Odd glove" }));
    fireEvent.click(dialog.getByRole("button", { name: "Dispose" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This item has already been claimed.");
    expect(client.getMutationCache().getAll().map(({ state }) => state.error)).toEqual([
      expect.objectContaining({ status: 400, code: "invalid" }),
    ]);
    expect(vi.mocked(staffRequest).mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
      ["/admin/makerspaces/3/lost-found/2/dispose", { method: "POST", body: JSON.stringify({ note: "" }) }],
    ]);
    expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });
});
