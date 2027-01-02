import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { answers } from "../../../test/lostAnswers";
import { DeskGiftForm } from "./DeskGiftForm";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
afterEach(() => { vi.useRealTimers(); });

it("money-once: the same gift typed again a minute later keeps its key and its time; a repeat books nothing, then a second equal gift is new", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-21T09:30:00Z") });
  const sent = answers(staffRequest, "/admin/makerspace/2/donations", ["lost", "repeat", {}]);
  const onClose = vi.fn();
  const client = new QueryClient();
  const refresh = vi.spyOn(client, "invalidateQueries");
  const open = () => {
    const view = render(<QueryClientProvider client={client}><DeskGiftForm makerspaceId={2} campaigns={[]} taxOn={false} onClose={onClose} /></QueryClientProvider>);
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Giver's name"), { target: { value: "Ravi" } });
    return view;
  };
  const record = () => fireEvent.click(screen.getByRole("button", { name: "Record gift" }));
  const first = open();
  record();
  expect(await screen.findByRole("alert")).toHaveTextContent(/^Your change may already be saved/);
  expect(refresh).toHaveBeenCalled();
  first.unmount();
  vi.setSystemTime(new Date("2026-12-21T09:33:00Z"));
  open();
  record();
  expect(await screen.findByRole("alert")).toHaveTextContent(/already saved on .* Nothing was booked now/);
  expect(sent.keys()[1]).toBe(sent.keys()[0]);
  expect(sent.bodies()[1]).toEqual(sent.bodies()[0]);
  record();
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(sent.keys()[2]).not.toBe(sent.keys()[0]);
  expect(sent.bodies()[2].settlement.received_at).not.toBe(sent.bodies()[0].settlement.received_at);
});
