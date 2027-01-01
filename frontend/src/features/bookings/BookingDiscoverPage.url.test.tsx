import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { BookingDiscoverPage } from "./BookingDiscoverPage";
import { wokuOff, wokuOn, wokus } from "../../test/woku";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), publicV1Request: vi.fn() }));

function show(entry: string) {
  const router = createMemoryRouter([{ path: "/discover/bookings", element: <BookingDiscoverPage /> }], { initialEntries: [entry] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}
beforeEach(() => { vi.mocked(publicV1Request).mockReset(); vi.mocked(publicV1Request).mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

// screens-07 F18
it("reads the search from the address, writes it back, and Back restores it", async () => {
  const router = show("/discover/bookings?q=laser");
  const box = screen.getByRole("searchbox", { name: "Search resources" });
  expect(box).toHaveValue("laser");
  await waitFor(() => expect(publicV1Request).toHaveBeenCalledWith("/discover/bookings/?q=laser&page=1"));
  fireEvent.change(box, { target: { value: "wood" } });
  fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "bench" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  await waitFor(() => expect(router.state.location.search).toBe("?q=wood&kind=bench"));
  await router.navigate(-1);
  await waitFor(() => expect(box).toHaveValue("laser"));
});

it("shows Woku nothing-here with an empty directory and lost-page when a search matches nothing", async () => {
  wokuOn();
  try {
    show("/discover/bookings");
    await screen.findByText(/No bookable rooms or machines match/);
    expect(wokus()).toEqual(["nothing-here"]);
    cleanup();
    show("/discover/bookings?q=zzz");
    await screen.findByText(/No bookable rooms or machines match/);
    expect(wokus()).toEqual(["lost-page"]);
  } finally { wokuOff(); }
});
