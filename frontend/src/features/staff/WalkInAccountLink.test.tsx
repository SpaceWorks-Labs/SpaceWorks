import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { WalkInAccountLink } from "./WalkInAccountLink";

// persona-fx-borrowers F7 (decision 2136): staff send a walk-in the link that makes their own account.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

function view() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <WalkInAccountLink makerspaceId={3} userId={9} email="walk@example.test" /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Send account link" }));
}

it("names no address where the desk does not see it", async () => {
  staffRequest.mockResolvedValue({ user_id: 9, account_link_sent: true });
  render(<QueryClientProvider client={new QueryClient()}><WalkInAccountLink makerspaceId={3} userId={9} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Send account link" }));
  expect(await screen.findByText("Link sent to the address on file. It works once, for 72 hours.")).toBeVisible();
});

beforeEach(() => { staffRequest.mockReset(); });

it("sends the link for this walk-in and says where it went", async () => {
  staffRequest.mockResolvedValue({ user_id: 9, account_link_sent: true });
  view();
  expect(await screen.findByText("Link sent to walk@example.test. It works once, for 72 hours.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/walk-in-members/9/account-link", { method: "POST" });
});

it("explains the daily limit in its own words", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(429, { code: "account_link_limit", detail: "x" }));
  view();
  expect(await screen.findByText("The link was sent several times today. Check the e-mail address, or try again tomorrow.")).toBeVisible();
});

it.each([
  ["account_link_not_possible", "An account link goes only to a walk-in whose record is active and has an e-mail address. The platform administrator can change both."],
  ["account_link_password_off", "Password sign-in is turned off here, so an account link would not work."],
])("says why no link can go out (%s)", async (code, sentence) => {
  staffRequest.mockRejectedValue(new StructuredApiError(409, { code, detail: "x" }));
  view();
  expect(await screen.findByText(sentence)).toBeVisible();
});
