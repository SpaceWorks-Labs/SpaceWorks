// screens-05 F9: a search with no match is not "nothing is public", and neither is a failed search.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import fixtures from "./domain-fixtures.test.json";
import { GalleryPage } from "./GalleryPage";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), tenantPublicRequest }));

const NOTHING_PUBLIC = "No projects are public yet.";
const all = { count: 1, results: [fixtures.gallery_entry], next: null, previous: null };
let found: () => Promise<unknown>;
beforeEach(() => { tenantPublicRequest.mockImplementation((_slug: string, path: string) => path.includes("q=") ? found() : Promise.resolve(all)); });

async function search() {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><GalleryPage makerspaceSlug="lab" publicToken="event"
    onDownload={async () => {}} projectHref={id => "/projects/" + id} renderMemberCard={() => null} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(fixtures.gallery_entry.title)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Search projects"), { target: { value: "submarine" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
}

it("says that no project matches, and Clear brings the projects back", async () => {
  found = () => Promise.resolve({ count: 0, results: [], next: null, previous: null });
  await search();
  expect(await screen.findByText("No projects match this search.")).toBeVisible();
  expect(screen.queryByText(NOTHING_PUBLIC)).toBeNull();
  fireEvent.click(screen.getAllByRole("button", { name: "Clear search" }).at(-1)!); // the search field has its own, above
  expect(await screen.findByText(fixtures.gallery_entry.title)).toBeVisible();
  expect(screen.getByLabelText("Search projects")).toHaveValue("");
});

it("does not call a failed search empty", async () => {
  found = () => Promise.reject(new StructuredApiError(500, { detail: "Broken" }));
  await search();
  await waitFor(() => expect(screen.getByText(/Search is not available for this gallery/)).toBeVisible());
  expect(screen.queryByText(NOTHING_PUBLIC)).toBeNull();
  expect(screen.queryByText("No projects match this search.")).toBeNull();
});
