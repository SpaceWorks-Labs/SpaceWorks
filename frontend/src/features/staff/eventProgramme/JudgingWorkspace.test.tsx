import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { JudgingWorkspace } from "./JudgingWorkspace";

vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));

it("offers an assigned sponsor from the second page (screens-03-r2b F4)", async () => {
  vi.mocked(staffRequest).mockImplementation(async path => (String(path).endsWith("/assigned-sponsors/?page=2")
    ? { count: 25, next: null, results: [{ id: 25, label: "Late Sponsor" }] }
    : { count: 25, next: "more", results: [{ id: 1, label: "Early Sponsor" }] }) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <JudgingWorkspace scope={{ eventId: 5, makerspaceId: 2, actorId: 9, context: "person" }} manager={false} judge={false} sponsor
      timezone="UTC" galleryEnabled={false} /></QueryClientProvider>);
  expect(await screen.findByRole("option", { name: "Late Sponsor" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Early Sponsor" })).toBeInTheDocument();
});
