import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { getMachineTypes, machineKeys } from "../../../machinesApi";
import { AdapterTypeProfiles } from "./AdapterTypeProfiles";

vi.mock("../../../machinesApi", async original => ({
  ...await original<typeof import("../../../machinesApi")>(), getMachineTypes: vi.fn(),
}));

it("offers recovery for a failed machine-type list and only shows empty text after success", async () => {
  vi.mocked(getMachineTypes)
    .mockRejectedValueOnce(new StructuredApiError(503, { code: "storage_unavailable" }))
    .mockResolvedValueOnce([]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AdapterTypeProfiles makerspaceId={5} /></QueryClientProvider>);
  await screen.findByRole("alert");
  expect(client.getQueryState(machineKeys.types(5))?.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(screen.queryByText("No machine types yet.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No machine types yet.")).toBeVisible();
});
