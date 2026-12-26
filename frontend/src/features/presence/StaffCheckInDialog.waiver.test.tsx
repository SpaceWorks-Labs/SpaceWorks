// Decision 2368 (backend-reds-2-r2 F1): a member refused for the waiver, a moved member included, is not told to
// tick a guest's desk box. The staff page asks for the member's own acceptance in plain words.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../lib/api";
import { StaffCheckInDialog } from "./StaffCheckInDialog";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));

it("asks a member refused for the waiver to accept it in their member area", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/memberships")) return { results: [{ id: 9, user: { id: 41, username: "moved.ada", display_name: "Ada Moved" } }] };
    if (path.includes("/check-in-guests?")) return { results: [] };
    if (!path.endsWith("/presence-sessions/check-in")) return {};
    throw new StructuredApiError(403, { code: "waiver_acceptance_required", detail: "Accept this space's current waiver first." });
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffCheckInDialog makerspaceId={3} presets={[60, 120]} onClose={() => undefined} onDone={() => undefined} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText(/Find a member or guest/), { target: { value: "ada" } });
  fireEvent.click(await screen.findByRole("radio", { name: /Ada Moved/ }));
  expect(screen.queryByLabelText("Waiver accepted at the desk")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Check in$/ }));
  expect(await screen.findByText("This member hasn't accepted this space's current waiver. Ask them to accept it in their member area, then check them in.")).toBeVisible();
  expect(screen.queryByText(/tick "Waiver accepted at the desk"/)).toBeNull();
});
