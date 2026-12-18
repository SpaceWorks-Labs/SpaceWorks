import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MemberGifts } from "./MemberGifts";

vi.mock("../../lib/tenant", () => ({ useTenantPath: () => (part: string) => "/" + part }));
vi.mock("../members/calendarFeeds/MemberCalendarLinks", () => ({ useSpaceSwitches: () => () => true }));
vi.mock("./donationsApi", async original => {
  const actual = await original<typeof import("./donationsApi")>();
  return { ...actual, donationsApi: { ...actual.donationsApi,
    memberGifts: vi.fn().mockResolvedValue([]),
    memberPledges: vi.fn().mockResolvedValue([{ id: 1, status: "active" }, { id: 2, status: "active" }]),
    changeMemberPledge: vi.fn().mockRejectedValue(new Error("Update unavailable")),
  } };
});
vi.mock("./PledgeCard", () => ({ PledgeCard: ({ pledge, pending, error, onAction }: {
  pledge: { id: number }; pending: boolean; error?: Error; onAction: (action: { action: string }) => void;
}) => <section aria-label={"Pledge " + pledge.id}>
  <button disabled={pending} onClick={() => onAction({ action: "pause" })}>Pause</button>
  {error ? <p role="alert">{error.message}</p> : null}
</section> }));

it("keeps an action refusal on the card that submitted it", async () => {
  render(<QueryClientProvider client={new QueryClient()}><MemberGifts makerspaceId={7} makerspaceSlug="lab" /></QueryClientProvider>);
  const first = within(await screen.findByRole("region", { name: "Pledge 1" }));
  const second = within(screen.getByRole("region", { name: "Pledge 2" }));
  fireEvent.click(first.getByRole("button", { name: "Pause" }));
  expect(await first.findByRole("alert")).toHaveTextContent("Update unavailable");
  expect(second.queryByRole("alert")).toBeNull();
  expect(second.getByRole("button", { name: "Pause" })).toBeEnabled();
});
