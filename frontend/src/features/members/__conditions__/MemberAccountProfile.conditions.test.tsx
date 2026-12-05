import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberAccountProfile } from "../MemberAccountProfile";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/member/makerspaces/7/account/profile";
const profile = { display_name: "Ada", first_name: "Ada", last_name: "L", phone: "" };

it("blocks a second profile submit while saving and reloads the server profile", async () => {
  let finish!: () => void;
  let saved = profile;
  request.mockImplementation(async (_path, init) => {
    if (init?.method !== "PATCH") return saved;
    await new Promise<void>(resolve => { finish = resolve; });
    saved = { ...profile, display_name: "Ada Maker" };
    return saved;
  });
  const client = show(<MemberAccountProfile makerspaceId={7} />);
  const input = await screen.findByRole("textbox", { name: "Display name" });
  fireEvent.change(input, { target: { value: "Ada Maker" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("button", { name: "Saving…" })).toBeDisabled();
  fireEvent.submit(input.closest("form")!);
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual([
    [path, { method: "PATCH", body: JSON.stringify({ ...profile, display_name: "Ada Maker" }) }],
  ]);
  finish();
  await waitFor(() => expect(client.getQueryData(["member", "account", 7, "profile"])).toEqual({ ...profile, display_name: "Ada Maker" }));
});

it("places profile validation beside the field and keeps the draft", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(400, { display_name: ["Ensure this field has no more than 200 characters."] });
    return profile;
  });
  show(<MemberAccountProfile makerspaceId={7} />);
  const input = await screen.findByRole("textbox", { name: "Display name" });
  fireEvent.change(input, { target: { value: "Ada Maker" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Ensure this field has no more than 200 characters.")).toBeVisible();
  expect(input).toHaveAccessibleDescription("Ensure this field has no more than 200 characters.");
  expect(input).toHaveValue("Ada Maker");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

for (const [title, status, code, detail, copy] of [
  ["explains profile permission_denied without Retry", 403, "permission_denied", "An active member account is required.", "An active member account is required."],
  ["explains profile feature_disabled without Retry", 404, "feature_disabled", "membership.self_service is turned off for this makerspace.", "membership.self_service is turned off for this makerspace."],
  ["explains profile not_found without Retry", 404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const) {
  it(title, async () => {
    request.mockImplementation(async (_path, init) => {
      if (init?.method) throw new StructuredApiError(status, { code, detail });
      return profile;
    });
    show(<MemberAccountProfile makerspaceId={7} />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Display name" }), { target: { value: "Ada Maker" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
}

it("retries a failed profile save with the existing draft", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return profile;
    if (++attempts === 1) throw new StructuredApiError(503, { detail: "Profile storage is unavailable." });
    return profile;
  });
  show(<MemberAccountProfile makerspaceId={7} />);
  fireEvent.change(await screen.findByRole("textbox", { name: "Display name" }), { target: { value: "Ada Maker" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Profile storage is unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Profile saved.")).toBeVisible();
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual(
    Array.from({ length: 2 }, () => [path, { method: "PATCH", body: JSON.stringify({ ...profile, display_name: "Ada Maker" }) }]),
  );
});
