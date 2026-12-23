/** line-web-04a P1-F3: a failed guest search is shown, not read as "no match". */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../lib/api";
import { StaffCheckInDialog } from "./StaffCheckInDialog";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));

it("shows an error when the guest search fails for a reason other than a refusal", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/memberships")) return { results: [] };
    throw new StructuredApiError(500, { detail: "boom" });
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffCheckInDialog makerspaceId={3} presets={[60, 120]} onClose={() => undefined} onDone={() => undefined} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText(/Find a member or guest/), { target: { value: "grace" } });
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByText("No active members or guest-pass holders match.")).toBeNull();
});
