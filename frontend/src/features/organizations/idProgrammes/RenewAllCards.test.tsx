import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { RenewAllCards } from "./RenewAllCards";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: request }));

beforeEach(() => { request.mockReset(); });

async function renewAll() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><RenewAllCards programmeId={9} approved={600} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Renew all approved cards…" }));
  const dialog = await screen.findByRole("dialog", { name: "Renew all 600 approved cards?" });
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Renew cards" }));
}

it("asks again until nothing is left, and shows the total", async () => {
  request.mockResolvedValueOnce({ changed: 500, remaining: 100 }).mockResolvedValueOnce({ changed: 100, remaining: 0 });
  await renewAll();
  expect(await screen.findByText("600 cards renewed.")).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(2);
  expect(request.mock.calls[0][0]).toBe("/admin/id-programmes/9/cards/decide");
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ action: "renew", all: true });
});

it("stops when a batch changes nothing", async () => {
  request.mockResolvedValue({ changed: 0, remaining: 40 });
  await renewAll();
  expect(await screen.findByText("0 cards renewed.")).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
});

it("keeps the first count visible when a later batch fails", async () => {
  request.mockResolvedValueOnce({ changed: 500, remaining: 100 }).mockRejectedValueOnce(new Error("Offline"));
  await renewAll();
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByText("500 cards renewed.")).toBeInTheDocument();
});
