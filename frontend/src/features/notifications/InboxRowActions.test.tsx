import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): a failed snooze or archive used to leave the inbox row unchanged and silent.
const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ memberRequest, staffRequest: vi.fn() }));

import { InboxRowActions } from "./InboxRowActions";

it("says why archiving failed and keeps the buttons", async () => {
  memberRequest.mockRejectedValue(new Error("This message can no longer be archived."));
  const changed = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <InboxRowActions path="/member/inbox" id={4} member archived={false} onChanged={changed} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This message can no longer be archived.");
  expect(screen.getByRole("button", { name: "Archive" })).toBeEnabled();
  expect(changed).not.toHaveBeenCalled();
});
