import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../../test/axe";
import { ProfilePhotoPanel } from "./ProfilePhotoPanel";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, memberRequest };
});

const empty = { has_photo: false, url: null, consent_at: null, consent_version: "", updated_at: null, width_px: 0, height_px: 0, crop: null };
const saved = { ...empty, has_photo: true, url: "https://signed.test/p.png", consent_at: "2026-11-01T10:00:00Z", consent_version: "2026-11" };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <ProfilePhotoPanel /></QueryClientProvider>);
}

beforeEach(() => { memberRequest.mockReset(); vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 200 }))); });

describe("ProfilePhotoPanel", () => {
  it("keeps the picker off until consent is ticked, and presigns nothing before then", async () => {
    memberRequest.mockResolvedValue(empty);
    const { container } = mount();
    expect(await screen.findByText("No profile photo yet.")).toBeVisible();
    const choose = screen.getByLabelText("Choose a photo");
    expect(choose).toBeDisabled();
    expect(screen.getByRole("button", { name: "Take a photo" })).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/I agree to keep this photo privately/));
    expect(choose).toBeEnabled();
    expect(memberRequest).toHaveBeenCalledTimes(1); // only the read; no presign
    await expectNoA11yViolations(container);
  });

  it("shows the private photo with its date and removes it through the server", async () => {
    memberRequest.mockImplementation(async (path: string, init?: RequestInit) =>
      init?.method === "DELETE" ? empty : path === "/member/profile-photo" ? saved : empty);
    mount();
    expect(await screen.findByAltText("Your profile photo")).toHaveAttribute("src", "https://signed.test/p.png");
    expect(screen.getByText(/On file since/)).toBeVisible();
    expect(screen.getByLabelText("Replace photo")).toBeDisabled(); // replacing needs a fresh consent tick too
    fireEvent.click(screen.getByRole("button", { name: "Remove photo" }));
    const dialog = screen.getByRole("dialog", { name: "Remove profile photo?" });
    expect(memberRequest).not.toHaveBeenCalledWith("/member/profile-photo", { method: "DELETE" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove photo" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/profile-photo", { method: "DELETE" }));
    expect(await screen.findByText("No profile photo yet.")).toBeVisible();
  });
});
