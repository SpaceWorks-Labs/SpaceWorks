import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PhotoReviewDialog } from "./PhotoReviewDialog";
import type { MemberCard } from "./types";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api");
  return { ...actual, staffRequest };
});

const card = { id: 9, printed_name: "Grace Hopper", photo_review_state: "pending" } as MemberCard;
const PATH = "/admin/member-cards/9/photo-review";

function mount(onDecided = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <PhotoReviewDialog makerspaceId={5} card={card} onClose={vi.fn()} onDecided={onDecided} /></QueryClientProvider>);
  return onDecided;
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) =>
    init?.method === "POST" ? {} : { photo_review_state: "pending", photo_url: "https://signed.test/face.png" });
});

describe("PhotoReviewDialog", () => {
  it("shows the photo and approves it", async () => {
    const decided = mount();
    expect(await screen.findByAltText("Photo for Grace Hopper")).toHaveAttribute("src", "https://signed.test/face.png");
    fireEvent.click(screen.getByRole("button", { name: "Approve photo" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(PATH, { method: "POST", body: JSON.stringify({ decision: "approve" }) }));
    await waitFor(() => expect(decided).toHaveBeenCalledWith("approve"));
  });

  it("will not reject without a note the member can read, then sends it", async () => {
    const decided = mount();
    await screen.findByAltText("Photo for Grace Hopper");
    fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
    const reject = screen.getByRole("button", { name: "Reject photo" });
    expect(reject).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Why is it not accepted/), { target: { value: "Face not visible" } });
    expect(reject).toBeEnabled();
    fireEvent.click(reject);
    const confirmation = await screen.findByRole("dialog", { name: "Reject this photo?" });
    fireEvent.click(within(confirmation).getByRole("button", { name: "Reject photo" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(PATH,
      { method: "POST", body: JSON.stringify({ decision: "reject", note: "Face not visible" }) }));
    await waitFor(() => expect(decided).toHaveBeenCalledWith("reject"));
  });

  it("cannot approve a photo that failed to load", async () => {
    staffRequest.mockResolvedValue({ photo_review_state: "pending", photo_url: null });
    mount();
    expect(await screen.findByText("The photo could not be shown.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve photo" })).toBeDisabled();
  });
});
