import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { publicV1Request, staffRequest } from "../../lib/api";
import { HostingInvitations } from "./HostingInvitations";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(),
  publicV1Request: vi.fn(), staffRequest: vi.fn() }));

const LINK = "https://app.example.test/hosting/invite#token=test-token";
const previousClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

afterEach(() => {
  if (previousClipboard) Object.defineProperty(navigator, "clipboard", previousClipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
  vi.clearAllMocks();
});

async function createInvitation(clipboard: { writeText: (text: string) => Promise<void> } | undefined) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: clipboard });
  vi.mocked(publicV1Request).mockResolvedValue({ hosting_requests: { enabled: true } });
  vi.mocked(staffRequest).mockImplementation(async (_path, init) => init?.method === "POST"
    ? { id: 1, invite_url: LINK, delivery_status: "sent", join_offered: false }
    : { count: 0, results: [] });
  render(<QueryClientProvider client={new QueryClient()}><HostingInvitations scope={{ makerspaceId: 1 }} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Their email"), { target: { value: "mira@example.test" } });
  const form = screen.getByRole("button", { name: "Send invitation" }).closest("form")!;
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  fireEvent.click(await screen.findByRole("button", { name: "Copy link" }));
  expect(vi.mocked(staffRequest).mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
}

it("announces when the invitation link is copied", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  await createInvitation({ writeText });
  expect(writeText).toHaveBeenCalledWith(LINK);
  // aud-a11y-r2 F4: a LiveStatus, so the page announcer reads it once.
  expect(await screen.findByText("Copied")).toHaveAttribute("role", "status");
});

it.each(["unavailable", "denied"])("selects the link for manual copying when the clipboard is %s", async condition => {
  await createInvitation(condition === "denied" ? { writeText: vi.fn().mockRejectedValue(new Error("Denied")) } : undefined);
  const link = await screen.findByRole<HTMLInputElement>("textbox", { name: "Invitation link" });
  expect(link).toHaveAttribute("readonly");
  expect(link).toHaveValue(LINK);
  await waitFor(() => expect(link).toHaveFocus());
  expect([link.selectionStart, link.selectionEnd]).toEqual([0, LINK.length]);
});

it.each([
  { who: "limited staff", scope: { makerspaceId: 1 }, limited: true, offered: false },
  { who: "whole-space staff", scope: { makerspaceId: 1 }, limited: false, offered: true },
  { who: "an organization", scope: { organizationId: 4 }, limited: true, offered: true },
])("shows $who the list, and the buttons only when the server accepts them", async ({ scope, limited, offered }) => {
  vi.mocked(publicV1Request).mockResolvedValue({ hosting_requests: { enabled: true } });
  vi.mocked(staffRequest).mockResolvedValue({ count: 1, results: [{ id: 9, space_name: "Harbour Lab", status: "invited",
    display_status: "invited", created_at: "2026-12-01T10:00:00Z", invite_expires_at: null }] });
  const client = new QueryClient();
  client.setQueryData(["staff", "makerspaces"], [{ id: 1, staff_limited: limited }]);
  render(<QueryClientProvider client={client}><HostingInvitations scope={scope} /></QueryClientProvider>);
  expect(await screen.findByText("Harbour Lab")).toBeInTheDocument();
  expect(Boolean(screen.queryByRole("button", { name: "Send invitation" }))).toBe(offered);
  expect(Boolean(screen.queryByRole("button", { name: "Cancel invitation" }))).toBe(offered);
  expect(Boolean(screen.queryByText("Your role is limited to one unit, so you can't change this."))).toBe(!offered);
});
