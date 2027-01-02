import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { NotificationDestinations } from "../NotificationDestinations";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest }));

const refuse = (status: number) => Object.assign(new Error("Server error"), { status });
const page = (results: { id: number; name: string }[], next: string | null = null) => ({ count: results.length, next, previous: null, results });
let typesFail = 0;
beforeEach(() => {
  typesFail = 0;
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/machine-types")) { if (typesFail) throw refuse(typesFail); return [{ id: 1, name: "Laser cutter" }]; }
    if (path.endsWith("/machines")) return page([{ id: 11, name: "First machine" }], "next");
    if (path.endsWith("/machines?page=2")) return page([{ id: 12, name: "Machine 201" }]);
    if (path.endsWith("/categories")) return page([]);
    return [];
  });
});
async function openForm() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <NotificationDestinations makerspaceId={4} availableChannels={["slack"]} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Add a room" }));
}

it("says the limits could not load and blocks Save instead of saving a room that hears everything (screens-04 F14)", async () => {
  typesFail = 500;
  await openForm();
  expect(await screen.findByText(/Couldn't load the machines and categories/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Save room" })).toBeDisabled();
  typesFail = 0;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("checkbox", { name: "Laser cutter" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Save room" })).toBeEnabled();
});

it("offers machines past the first page", async () => {
  await openForm();
  expect(await screen.findByRole("checkbox", { name: "Machine 201" })).toBeVisible();
});

it("treats a refused list as an area this space does not have", async () => {
  typesFail = 404;
  await openForm();
  expect(await screen.findByRole("checkbox", { name: "First machine" })).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "Save room" })).toBeEnabled());
  expect(screen.queryByRole("checkbox", { name: "Laser cutter" })).toBeNull();
});
