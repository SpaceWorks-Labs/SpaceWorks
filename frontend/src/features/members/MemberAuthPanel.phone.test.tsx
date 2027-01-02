import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { MemberAuthPanel } from "./MemberAuthPanel";

const { publicV1Request, staffRequest } = vi.hoisted(() => ({ publicV1Request: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request, staffRequest, setAccessToken: vi.fn() }));
vi.mock("../auth/SocialSignInButtons", () => ({ SocialSignInButtons: () => null }));

const mount = () => render(<QueryClientProvider client={new QueryClient()}><MemberAuthPanel onAuthenticated={vi.fn()} /></QueryClientProvider>);

beforeEach(() => { publicV1Request.mockReset(); staffRequest.mockReset(); });

it("offers phone sign-in only when /config carries the phone_login switch", async () => {
  publicV1Request.mockResolvedValue({ phone_login: { enabled: true } });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Continue with phone" }));
  expect(await screen.findByRole("heading", { name: "Sign in with your phone" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Use another sign-in method" }));
  expect(await screen.findByRole("button", { name: "Continue with phone" })).toBeVisible();
});

it("hides phone sign-in when the login-method switch is off (key absent from /config)", async () => {
  publicV1Request.mockResolvedValue({});
  mount();
  await screen.findByLabelText("Email");
  expect(screen.queryByRole("button", { name: "Continue with phone" })).not.toBeInTheDocument();
});

it("hides phone sign-in when the config request fails", async () => {
  publicV1Request.mockRejectedValue(new Error("offline"));
  mount();
  await screen.findByLabelText("Email");
  expect(screen.queryByRole("button", { name: "Continue with phone" })).not.toBeInTheDocument();
});
