import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ProfilePhotoPanel } from "./ProfilePhotoPanel";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), memberRequest }));
vi.mock("../../../components/photo-crop/PhotoPicker", () => ({
  PhotoPicker: ({ onPhoto, disabled }: { onPhoto: (photo: Blob) => void; disabled: boolean }) =>
    <button type="button" disabled={disabled} onClick={() => {
      const photo = new Blob(["photo"], { type: "image/jpeg" });
      onPhoto(photo);
      onPhoto(photo);
    }}>Use this photo</button>,
}));

it("finalizes one profile photo when the picker submits twice before pending state renders", async () => {
  memberRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") return { object_key: "staging/example", url: "https://upload.example.test", method: "PUT" };
    return { has_photo: init?.method === "PUT" };
  });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 200 })));
  try {
    render(<QueryClientProvider client={new QueryClient()}><ProfilePhotoPanel /></QueryClientProvider>);
    fireEvent.click(screen.getByLabelText(/I agree to keep this photo privately/));
    fireEvent.click(screen.getByRole("button", { name: "Use this photo" }));
    expect(await screen.findByText("Photo saved.")).toBeVisible();
    expect(memberRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
    const finalizations = memberRequest.mock.calls.filter(([, init]) => init?.method === "PUT");
    expect(finalizations).toHaveLength(1);
    expect(JSON.parse(String(finalizations[0][1]?.body))).toEqual({ object_key: "staging/example", consent: true });
  } finally {
    vi.unstubAllGlobals();
  }
});
