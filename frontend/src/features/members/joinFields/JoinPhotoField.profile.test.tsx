import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { Avatar } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { JoinPhotoField } from "./JoinPhotoField";

const { memberRequest, memberRequestBlob } = vi.hoisted(() => ({ memberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, memberRequest, memberRequestBlob };
});

function mount(onFile = vi.fn(), onConsent = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <JoinPhotoField required={false} file={null} consent={false} onFile={onFile} onConsent={onConsent} /></QueryClientProvider>);
  return { onFile, onConsent };
}

beforeEach(() => { memberRequest.mockReset(); memberRequestBlob.mockReset(); });

describe("JoinPhotoField: use my profile photo", () => {
  it("prefills the join photo with a copy of the profile photo and never ticks the space's consent for them", async () => {
    memberRequestBlob.mockResolvedValue(new Blob(["png"], { type: "image/png" }));
    const { onFile, onConsent } = mount();
    fireEvent.click(screen.getByRole("button", { name: "Use my profile photo" }));
    await waitFor(() => expect(onFile).toHaveBeenCalledTimes(1));
    const chosen = onFile.mock.calls[0][0] as File;
    expect(chosen).toBeInstanceOf(File);
    expect(chosen.name).toBe("profile-photo.png");
    expect(memberRequestBlob).toHaveBeenCalledWith("/member/profile-photo/content");
    // A new photo clears any earlier consent; it is never ticked for them. The join asks for this space's own consent below the photo.
    expect(onConsent).not.toHaveBeenCalledWith(true);
    expect(onConsent).toHaveBeenLastCalledWith(false);
  });

  it("tells a person with no profile photo so (404) and uploads nothing", async () => {
    memberRequestBlob.mockRejectedValue(new StructuredApiError(404, { detail: "Not found" }));
    const { onFile } = mount();
    fireEvent.click(screen.getByRole("button", { name: "Use my profile photo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You have no profile photo yet.");
    expect(onFile).not.toHaveBeenCalled();
    expect(memberRequest).not.toHaveBeenCalled(); // nothing is requested until the button is pressed
  });

  it("falls back to choosing a photo when the profile photo cannot be read", async () => {
    memberRequestBlob.mockRejectedValue(new Error("gone"));
    const { onFile } = mount();
    fireEvent.click(screen.getByRole("button", { name: "Use my profile photo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not use your profile photo. Choose a photo instead.");
    expect(onFile).not.toHaveBeenCalled();
  });
});

describe("Avatar with a photo", () => {
  it("shows the picture with the person's name instead of initials", () => {
    render(<Avatar name="Grace Hopper" src="https://signed.test/p.png" />);
    expect(screen.getByRole("img", { name: "Grace Hopper" })).toHaveAttribute("src", "https://signed.test/p.png");
    expect(screen.queryByText("GH")).not.toBeInTheDocument();
  });

  it("keeps the initials without one", () => {
    render(<Avatar name="Grace Hopper" src={null} />);
    expect(screen.getByRole("img", { name: "Grace Hopper" })).toHaveTextContent("GH");
  });
});
