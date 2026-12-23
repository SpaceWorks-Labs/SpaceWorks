import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, publicV1Request } from "../../../lib/api";
import { HandleField } from "./HandleField";

vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), publicV1Request: vi.fn() }));

let me: Record<string, unknown>;
const show = (handle: string | null) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HandleField handle={handle} /></QueryClientProvider>);

beforeEach(() => {
  me = {};
  vi.mocked(memberRequest).mockReset().mockImplementation(async path => path === "/auth/me" ? me : { handle: "ada.l", claimed_at: "", changed_at: "" });
  // The anonymous check cannot know whose name it is, so the released name reads as taken.
  vi.mocked(publicV1Request).mockReset().mockResolvedValue({ available: false, reason: "taken", suggestion: null });
});

it("offers the released name back during the wait instead of a form that cannot succeed (screens-08 F1)", async () => {
  me = { handle: null, handle_required: false, released_handle: "ada.l", handle_wait_until: "2027-01-22T10:00:00Z" };
  show(null);
  fireEvent.click(await screen.findByRole("button", { name: "Take back @ada.l" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/profile/handle", { method: "POST", body: JSON.stringify({ handle: "ada.l" }) }));
  expect(screen.getByText(/choose a different handle from .*2027/)).toBeVisible();
  expect(screen.queryByLabelText("Username")).toBeNull();
});

it("says what the 30-day wait means before releasing", () => {
  show("ada.l");
  fireEvent.click(screen.getByRole("button", { name: "Release handle" }));
  expect(screen.getByRole("dialog", { name: "Release your handle?" })).toHaveTextContent("For 30 days you can take @ada.l back, but you can't choose a different handle.");
});

it("still offers the choice to someone who never had a handle", async () => {
  me = { handle: null, handle_required: true, released_handle: null };
  show(null);
  expect(await screen.findByLabelText("Username")).toBeVisible();
});
