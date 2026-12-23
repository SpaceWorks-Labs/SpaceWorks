import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { CardPhotoStatus } from "./CardPhotoStatus";
import { UseProfilePhoto } from "./UseProfilePhoto";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, memberRequest };
});

const photo = { has_photo: true, url: "https://signed.test/p.png", consent_at: "2026-11-01T10:00:00Z", consent_version: "2026-11", updated_at: null, width_px: 1, height_px: 1, crop: null };
const COPY = "/member/makerspaces/5/member-card/photo/from-profile";

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><UseProfilePhoto makerspaceId={5} /></QueryClientProvider>);
  return client;
}

beforeEach(() => { memberRequest.mockReset(); });

describe("UseProfilePhoto", () => {
  it("asks for the card's OWN consent before copying, then sends it", async () => {
    memberRequest.mockImplementation(async (path: string) => (path === "/member/profile-photo" ? photo : {}));
    mount();
    const button = await screen.findByRole("button", { name: "Use my profile photo for my card" });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/stored privately on my member card/));
    expect(button).toBeEnabled();
    fireEvent.click(button);
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(COPY, { method: "POST", body: JSON.stringify({ consent: true, consent_version: "2026-12", consent_locale: "en" }) }));
    expect(await screen.findByText("Your card now has a copy of your profile photo.")).toBeVisible();
  });

  it("points at the profile when there is no photo to copy and offers no button", async () => {
    memberRequest.mockResolvedValue({ ...photo, has_photo: false, url: null });
    mount();
    expect(await screen.findByText("Add a profile photo in your profile to reuse it for your card.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Use my profile photo/ })).not.toBeInTheDocument();
  });

  it("says so when the space has turned the copy off (404) instead of showing a raw error", async () => {
    memberRequest.mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === COPY && options?.method === "POST") {
        throw new StructuredApiError(404, { detail: "Not found.", code: "not_found" });
      }
      return photo;
    });
    const client = mount();
    fireEvent.click(await screen.findByLabelText(/stored privately on my member card/));
    fireEvent.click(screen.getByRole("button", { name: "Use my profile photo for my card" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(COPY, { method: "POST", body: JSON.stringify({ consent: true, consent_version: "2026-12", consent_locale: "en" }) }));
    expect(await screen.findByText("This makerspace does not copy profile photos onto cards.")).toBeVisible();
    expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 404, code: "not_found" });
    expect(screen.queryByRole("button", { name: /Use my profile photo for my card|Retry/ })).toBeNull();
  });
});

describe("CardPhotoStatus", () => {
  const base = { photo_review_state: "none" as const, photo_review_note: "", photo_reprint_needed: false };
  it("explains a pending photo, a rejection with the staff note, and a stale printed face", () => {
    const { rerender } = render(<CardPhotoStatus card={{ ...base, photo_review_state: "pending" }} />);
    expect(screen.getByText("Your photo is waiting for staff approval.")).toBeVisible();
    rerender(<CardPhotoStatus card={{ ...base, photo_review_state: "rejected", photo_review_note: "Face not visible" }} />);
    expect(screen.getByText("Your photo was not accepted.")).toBeVisible();
    expect(screen.getByText(/Face not visible/)).toBeVisible();
    rerender(<CardPhotoStatus card={{ ...base, photo_reprint_needed: true }} />);
    expect(screen.getByText("Your photo changed after your card was printed.")).toBeVisible();
    rerender(<CardPhotoStatus card={base} />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
    expect(document.body.textContent).toBe("");
  });
});
