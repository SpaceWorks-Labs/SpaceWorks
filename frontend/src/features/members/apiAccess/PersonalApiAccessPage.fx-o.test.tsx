import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PersonalApiAccessPage } from "./PersonalApiAccessPage";

const { create } = vi.hoisted(() => ({ create: vi.fn() }));
vi.mock("./personalApiAccessApi", async original => {
  const actual = await original<typeof import("./personalApiAccessApi")>();
  return { ...actual, createAccessToken: create, listAccessTokens: vi.fn().mockResolvedValue([]),
    listConnectedApps: vi.fn().mockResolvedValue([]), getPersonScopes: vi.fn().mockResolvedValue({
      scopes: [{ value: "account:read", label: "Read account", description: "Read details", needs_space: false }],
      staff_spaces: [],
    }) };
});

it("lets a member clear the expiry field and submit a new value", async () => {
  create.mockResolvedValue({ token: "swpat_token" });
  render(<QueryClientProvider client={new QueryClient()}><PersonalApiAccessPage /></QueryClientProvider>);
  const days = await screen.findByRole("spinbutton", { name: /Expires after/ });
  fireEvent.change(days, { target: { value: "" } });
  expect(days).toHaveValue(null);
  fireEvent.change(days, { target: { value: "7" } });
  fireEvent.blur(days);
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Calendar" } });
  fireEvent.click(await screen.findByRole("checkbox", { name: /Read account/ }));
  fireEvent.click(screen.getByRole("button", { name: "Create token" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith(
    { name: "Calendar", scopes: ["account:read"], makerspace: null, expires_in_days: 7 }, expect.any(String),
  ));
});

it("keeps an emptied expiry empty on leaving the box and creates no token until days are typed (line-web-04b-r5)", async () => {
  create.mockReset();
  create.mockResolvedValue({ token: "swpat_token" });
  render(<QueryClientProvider client={new QueryClient()}><PersonalApiAccessPage /></QueryClientProvider>);
  const days = await screen.findByRole("spinbutton", { name: /Expires after/ });
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Calendar" } });
  fireEvent.click(await screen.findByRole("checkbox", { name: /Read account/ }));
  fireEvent.change(days, { target: { value: "" } });
  fireEvent.blur(days);
  expect(days).toHaveValue(null);
  expect(screen.getByText("Enter a number.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Create token" })).toBeDisabled();
  fireEvent.submit(days.closest("form")!);
  expect(create).not.toHaveBeenCalled();
  fireEvent.change(days, { target: { value: "500" } });
  fireEvent.blur(days);
  expect(days).toHaveValue(365);
  fireEvent.click(screen.getByRole("button", { name: "Create token" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith(
    { name: "Calendar", scopes: ["account:read"], makerspace: null, expires_in_days: 365 }, expect.any(String),
  ));
});
