import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { UseProfilePhoto } from "../../../members/memberCard/UseProfilePhoto";
import { ProfilePhotoPanel } from "../ProfilePhotoPanel";
import { profilePhotoKey } from "../profilePhotoApi";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<object>(), memberRequest: request }));
beforeEach(() => { request.mockReset(); });

const path = "/member/profile-photo";
const empty = { has_photo: false, url: null, consent_at: null };
const photo = { ...empty, has_photo: true, url: "/photo.jpg" };
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

it("cancels removal without writing and removes the private photo only after confirmation", async () => {
  request.mockImplementation(async (_path, init) => init?.method === "DELETE" ? empty : photo);
  const cache = client();
  render(<QueryClientProvider client={cache}><ProfilePhotoPanel /></QueryClientProvider>);
  const start = await screen.findByRole("button", { name: "Remove photo" });
  fireEvent.click(start);
  let dialog = screen.getByRole("dialog", { name: "Remove profile photo?" });
  expect(within(dialog).getByText("This removes the private photo from your account. You can upload a new one at any time.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[path]]);
  fireEvent.click(start);
  dialog = screen.getByRole("dialog", { name: "Remove profile photo?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove photo" }));
  await waitFor(() => expect(cache.getQueryData(profilePhotoKey)).toEqual(empty));
  expect(request.mock.calls).toEqual([[path], [path, { method: "DELETE" }]]);
});

it("retries loading the private photo after an outage", async () => {
  request.mockRejectedValueOnce(apiError(503, { code: "service_unavailable", detail: "Profile photos are unavailable." })).mockResolvedValue(photo);
  const cache = client();
  render(<QueryClientProvider client={cache}><ProfilePhotoPanel /></QueryClientProvider>);
  expect(await screen.findByText("Profile photos are unavailable.")).toBeVisible();
  expect(cache.getQueryState(profilePhotoKey)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("img", { name: "Your profile photo" })).toBeVisible();
  expect(request.mock.calls).toEqual([[path], [path]]);
});

it.each([
  ["not_found", "Not found."],
  ["feature_disabled", "Copying is off."],
] as const)("shows the copy-unavailable message for a 404 %s on the card copy", async (code, detail) => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw apiError(404, { code, detail });
    return photo;
  });
  const cache = client();
  render(<QueryClientProvider client={cache}><UseProfilePhoto makerspaceId={5} /></QueryClientProvider>);
  const button = await screen.findByRole("button", { name: "Use my profile photo for my card" });
  fireEvent.click(screen.getByRole("checkbox", { name: /I agree to this photo/ }));
  fireEvent.click(button);
  expect(await screen.findByText("This makerspace does not copy profile photos onto cards.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code });
  expect(screen.queryByText(detail)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(button).not.toBeInTheDocument();
  expect(request.mock.calls).toEqual([[path], ["/member/makerspaces/5/member-card/photo/from-profile", {
    method: "POST", body: '{"consent":true,"consent_version":"2026-12","consent_locale":"en"}',
  }]]);
});
