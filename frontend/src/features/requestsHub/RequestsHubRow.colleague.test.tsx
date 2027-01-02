import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";

import { RequestsHubRow } from "./RequestsHubRow";
import type { HubPerson } from "./requestsHubApi";

// unit-scope-wider-6 F5: staff of another unit come without an account id, so there is nothing to filter by.
it.each<[string, HubPerson, number]>([
  ["a person the reader may know", { id: 9, name: "Ada" }, 1],
  ["a colleague of another unit", { id: null, name: "A colleague" }, 0],
])("the requester filter for %s", (_who, requester, offered) => {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <RequestsHubRow makerspaceId={4} routing={{ slug: "lab", guestOnly: false, singleTenantLocked: false }} onOnlyRequester={() => undefined} row={{
      type: "card_design", area: "people", id: "1", title: "Card", subtitle: "", status: "pending_approval",
      created_at: "2026-12-01T10:00:00Z", due_at: null, overdue: false, requester, assignee: null,
      link: { tab: "events", filters: {} }, quick_actions: [] }} />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByText(new RegExp(requester.name))).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "More for Card" }));
  expect(screen.getByRole("menuitem", { name: "Open" })).toBeInTheDocument();
  expect(screen.queryAllByRole("menuitem", { name: `Only requests from ${requester.name}` })).toHaveLength(offered);
});
