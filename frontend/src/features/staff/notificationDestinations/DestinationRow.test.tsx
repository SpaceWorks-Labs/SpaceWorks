import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DestinationRow } from "./DestinationRow";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: vi.fn() }));

it("names the channel and the scope in words, never the raw channel code (UX-B 1.0.0)", () => {
  const destination = { id: 1, label: "Ops room", channel: "webhook", credential_set: true, is_active: true,
    scope: { machine_ids: [1], machine_type_ids: [2], category_ids: [] } };
  render(<QueryClientProvider client={new QueryClient()}>
    <DestinationRow {...({ basePath: "/x", destination, makerspaceId: 7, onDelete: () => {}, options: { machines: [], machine_types: [], categories: [] } } as unknown as Parameters<typeof DestinationRow>[0])} />
  </QueryClientProvider>);
  expect(screen.getByText("Signed webhook")).toBeInTheDocument();
  expect(screen.queryByText("webhook")).toBeNull();
  expect(screen.getByText("Limited to 2 machines, types or categories")).toBeInTheDocument();
});
