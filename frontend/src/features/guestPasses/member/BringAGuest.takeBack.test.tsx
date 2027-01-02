import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { BringAGuest } from "./BringAGuest";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));

let open: string[];
let remaining: number;
beforeEach(() => {
  open = []; remaining = 2;
  vi.mocked(memberRequest).mockReset().mockImplementation(async (path: string, options?: RequestInit) => {
    const body = options?.body ? JSON.parse(options.body as string) as { email: string } : null;
    if (path.endsWith("/withdraw")) { open = open.filter((email) => email !== body!.email); return { detail: "The invitation is taken back." }; }
    if (options?.method === "POST") { open = [body!.email, ...open]; return { detail: "If that e-mail belongs to an account, they have a pass." }; }
    if (path.endsWith("/invitations")) return open.map((email) => ({ email, invited_at: "2026-12-24T09:00:00Z", ends_at: "2026-12-25T00:00:00Z" }));
    if (path.includes("/guest-passes/sponsored")) return [];
    return { guest_passes: { limit: 2, used: 2 - remaining, remaining } };
  });
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <BringAGuest makerspaceId={3} /></QueryClientProvider>);
const posts = () => vi.mocked(memberRequest).mock.calls.filter(([path]) => path.endsWith("/withdraw")).map(([, options]) => JSON.parse(options!.body as string));

it("says that every address uses a place and takes a mistyped one back", async () => {
  show();
  expect(await screen.findByText(/Each address you invite today uses one place, also a wrong one/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Guest's e-mail"), { target: { value: "wrong@example.org" } });
  fireEvent.click(screen.getByRole("button", { name: "Bring guest" }));
  fireEvent.click(await screen.findByRole("button", { name: "Wrong address? Take it back" }));
  expect(await screen.findByText("The invitation is taken back.")).toBeVisible();
  expect(posts()).toEqual([{ email: "wrong@example.org" }]);
  expect(screen.queryByRole("button", { name: "Wrong address? Take it back" })).toBeNull();
  await waitFor(() => expect(screen.queryByText("wrong@example.org")).toBeNull());
});

it("lists today's open addresses after a reload and never advises withdrawing an unlisted pass", async () => {
  open = ["old@example.org"]; remaining = 0;
  show();
  expect((await screen.findAllByText(/You have used all your places for today\. Take back an invitation/)).length).toBeGreaterThan(0);
  fireEvent.click(await screen.findByRole("button", { name: "Take back the invitation to old@example.org" }));
  await waitFor(() => expect(posts()).toEqual([{ email: "old@example.org" }]));
});
