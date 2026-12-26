import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { answers } from "../../test/lostAnswers";
import { CashHandoverDialog } from "./CashHandoverDialog";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

it("money-once: the same hand-over after a lost answer keeps its key; a repeat books nothing and the next press is new", async () => {
  const sent = answers(staffRequest, "/admin/makerspace/3/billing/cash-handovers", ["lost", "repeat", {}]);
  const onDone = vi.fn(), onFailed = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><CashHandoverDialog makerspaceId={3} onClose={vi.fn()} onDone={onDone} onFailed={onFailed}
    holder={{ collector_id: 7, collector: "Asha", currency: "usd", cash_in_hand: "40.00" }} /></QueryClientProvider>);
  const record = () => fireEvent.click(screen.getByRole("button", { name: "Record hand-over" }));
  record();
  expect(await screen.findByRole("alert")).toHaveTextContent(/^Your change may already be saved/);
  expect(onFailed).toHaveBeenCalledTimes(1);
  record();
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/already saved on .* Nothing was booked now/));
  expect(onDone).not.toHaveBeenCalled();
  record();
  await waitFor(() => expect(onDone).toHaveBeenCalled());
  const [first, second, third] = sent.keys();
  expect(second).toBe(first);
  expect(third).not.toBe(first);
});
