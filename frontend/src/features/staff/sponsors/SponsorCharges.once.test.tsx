import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { answers } from "../../../test/lostAnswers";
import { SponsorCharges } from "./SponsorMoneyAndEvents";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../units/unitLimit", async original => ({ ...(await original<object>()), useUnitLimited: () => false }));

it("money-once: the same amount after a lost answer keeps its key; a repeat books nothing and the next press is new", async () => {
  const path = "/admin/makerspace/2/sponsors/7/charges";
  const sent = answers(staffRequest, path, ["lost", "repeat", { id: 1, event: null }],
    called => called.includes("event-options") ? { count: 0, next: null, previous: null, results: [] } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <SponsorCharges makerspaceId={2} sponsorId={7} canRecord /></QueryClientProvider>);
  const amount = await screen.findByLabelText("Amount");
  fireEvent.change(amount, { target: { value: "500" } });
  const send = () => fireEvent.submit(amount.closest("form")!);
  const reads = () => staffRequest.mock.calls.filter(([called, init]) => called === path && !init).length;
  const before = reads();
  send();
  expect(await screen.findByText(/^Your change may already be saved/)).toBeInTheDocument();
  await waitFor(() => expect(reads()).toBeGreaterThan(before));
  send();
  expect(await screen.findByText(/already saved on .* Nothing was booked now/)).toBeInTheDocument();
  expect(amount).toHaveValue(500);
  send();
  await waitFor(() => expect(amount).toHaveValue(null));
  const [first, second, third] = sent.keys();
  expect(second).toBe(first);
  expect(third).not.toBe(first);
});
