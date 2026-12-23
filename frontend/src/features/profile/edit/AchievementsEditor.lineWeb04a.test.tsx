/** line-web-04a P1-F1: the achievement date limit is the person's own day, not the UTC day. */
process.env.TZ = "Asia/Kolkata";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AccountProfile } from "../accountProfileTypes";
import { AchievementsEditor } from "./AchievementsEditor";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: request }));

afterEach(() => { vi.useRealTimers(); request.mockReset(); });

it("lets a member east of UTC pick today after local midnight", async () => {
  // 20:30Z on 18 Dec is 02:00 on 19 Dec in India; the UTC day is still the 18th.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-18T20:30:00Z"));
  request.mockResolvedValue([]);
  const profile = { achievements: { verified: [] } } as unknown as AccountProfile;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AchievementsEditor profile={profile} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: /Add an achievement/ }));
  const date = await screen.findByLabelText("Date");
  expect(date).toHaveAttribute("max", "2026-12-19");
});
