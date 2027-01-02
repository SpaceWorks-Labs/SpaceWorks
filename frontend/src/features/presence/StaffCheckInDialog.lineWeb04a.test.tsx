/** line-web-04a P1-F3: a failed guest search is shown, not read as "no match"; r2 F7: with guest passes off, no match is said. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../lib/api";
import { StaffListContext } from "../staff/StaffListContext";
import { StaffCheckInDialog } from "./StaffCheckInDialog";

type StaffListValue = React.ContextType<typeof StaffListContext>;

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
  expect(screen.queryByText(/No active members or guest-pass holders match/)).toBeNull();
});

it("says no member matches when guest passes are off (line-web-04a-r2 F7)", async () => {
  vi.mocked(staffRequest).mockClear(); // the first test made a guest search call
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/memberships")) return { results: [] };
    throw new Error(`guest search must not run: ${path}`);
  });
  const makerspace = { id: 3, enabled_modules: ["membership"], enabled_features: [] } as unknown as StaffListValue["makerspace"];
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace } as StaffListValue}>
      <StaffCheckInDialog makerspaceId={3} presets={[60, 120]} onClose={() => undefined} onDone={() => undefined} />
    </StaffListContext.Provider>
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText(/Find a member/), { target: { value: "nobody" } });
  expect(await screen.findByText("No active members match.")).toBeInTheDocument();
  expect(screen.queryByText(/A guest a member invited/)).toBeNull();
  expect(vi.mocked(staffRequest).mock.calls.every(([path]) => String(path).startsWith("/admin/memberships"))).toBe(true);
});
