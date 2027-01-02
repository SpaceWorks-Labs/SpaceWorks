import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { EventStationSettings } from "./EventStationSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<object>("../../lib/api")), staffRequest }));
const original = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => { if (original) Object.defineProperty(navigator, "clipboard", original); else Reflect.deleteProperty(navigator, "clipboard"); });

it("P6-F14: a refused clipboard says so and shows the station address to copy by hand", async () => {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: () => Promise.reject(new Error("denied")) } });
  staffRequest.mockResolvedValue({ configured: true, enabled: true, version: 1, station_url: "https://desk.example.org/station/abc" });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><EventStationSettings eventId={5} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Copy URL" }));
  expect(await screen.findByText("Couldn't copy. Select the station address below and copy it yourself.")).toBeInTheDocument();
  expect(screen.getByText("https://desk.example.org/station/abc")).toBeInTheDocument();
});
