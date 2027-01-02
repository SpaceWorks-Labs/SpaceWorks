import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { BringAGuest } from "./BringAGuest";

const { invite } = vi.hoisted(() => ({ invite: vi.fn() }));
vi.mock("../api", async original => {
  const actual = await original<typeof import("../api")>();
  return { ...actual, guestMemberApi: { ...actual.guestMemberApi, sponsor: invite, sponsored: vi.fn().mockResolvedValue([]) } };
});
vi.mock("../../members/MemberAllowances", () => ({
  useMemberAllowances: () => ({}), memberAllowancesKey: () => ["member", "allowances"],
}));

it("keeps the key on retry but starts a new invite when the recipient changes", async () => {
  invite.mockRejectedValue(new StructuredApiError(503, { code: "unavailable", detail: "Please try again." }));
  render(<QueryClientProvider client={new QueryClient()}><BringAGuest makerspaceId={7} /></QueryClientProvider>);
  const email = screen.getByLabelText("Guest's e-mail");
  fireEvent.change(email, { target: { value: "first@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Bring guest" }));
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  await waitFor(() => expect(invite).toHaveBeenCalledTimes(2));
  expect(invite.mock.calls[0][2]).toBe(invite.mock.calls[1][2]);
  await waitFor(() => expect(email).toBeEnabled());
  fireEvent.change(email, { target: { value: "second@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Bring guest" }));
  await waitFor(() => expect(invite).toHaveBeenCalledTimes(3));
  expect(invite.mock.calls[2][2]).not.toBe(invite.mock.calls[1][2]);
});
