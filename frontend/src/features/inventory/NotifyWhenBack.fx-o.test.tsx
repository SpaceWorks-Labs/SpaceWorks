import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { NotifyWhenBack } from "./NotifyWhenBack";

const { request, token } = vi.hoisted(() => ({ request: vi.fn(), token: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  getAccessToken: token, tenantPublicRequest: request }));

it.each([
  [false, { mode: "status_only", label: "Unavailable" }],
  [true, { mode: "status_only", label: "Available" }],
  [true, null],
] as const)("offers no watch where subscription is unavailable", (signedIn, availability) => {
  request.mockClear();
  token.mockReturnValue(signedIn ? "token" : "");
  render(<QueryClientProvider client={new QueryClient()}><NotifyWhenBack slug="lab" productId={7} availability={availability} /></QueryClientProvider>);
  expect(screen.queryByRole("button")).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

it("loads an existing watch when revisiting an out-of-stock item", async () => {
  token.mockReturnValue("token");
  request.mockResolvedValue({ subscribed: true });
  render(<QueryClientProvider client={new QueryClient()}><NotifyWhenBack slug="lab" productId={7} availability={{ mode: "status_only", label: "Unavailable" }} /></QueryClientProvider>);
  expect(await screen.findByRole("button", { name: "Cancel notification" })).toBeVisible();
  expect(request).toHaveBeenCalledWith("lab", "/public/lab/inventory/7/watch/");
});
