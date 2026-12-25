import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { LedgerEntryForm } from "./LedgerEntryForm";

afterEach(() => vi.useRealTimers());

it("names the event it was opened for and dates the entry on the space's day", () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-30T20:00:00Z"));
  render(<QueryClientProvider client={new QueryClient()}>
    <LedgerEntryForm makerspaceId={1} forEventId={7} forEventName="Open day 2024" timeZone="Asia/Kolkata" onClose={vi.fn()}
      access={{ everything: true, record_everything: true, domains: [], record_domains: [], machine_type_ids: null, default_currency: "inr" } as never} />
  </QueryClientProvider>);
  expect(screen.getByText("For the event: Open day 2024")).toBeVisible();
  expect(screen.queryByLabelText("Find an event")).toBeNull();
  expect(screen.getByLabelText("Date")).toHaveValue("2026-12-01");
});
