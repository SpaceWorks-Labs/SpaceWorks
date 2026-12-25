import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterControls } from "./AdapterControls";
import type { Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const binding: Binding = { id: "b2", target_type: "machine", machine_id: 3, target_id: "", external_ref: "", capabilities: ["control", "door.access"], enabled: true, status: null };
const keys = () => staffRequest.mock.calls.map(([, init]) => (init as { headers: Record<string, string> }).headers["Idempotency-Key"]);
const press = async (name: string, calls: number) => {
  const button = screen.getByRole("button", { name });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  if (name !== "Pause") fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name })); // decision 2352
  await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(calls));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
};

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Try later." }));
  render(<QueryClientProvider client={new QueryClient()}><AdapterControls makerspaceId={1} adapterId="a1" binding={binding} name="Laser" disabled={false} /></QueryClientProvider>);
});

it.each(["Pause", "Cancel job", "Power off"])("%s pressed again after a failure is a new command", async name => {
  await press(name, 1);
  await press(name, 2);
  const [first, second] = keys();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(second).not.toBe(first);
});

it.each(["Resume", "Unlock door"])("%s pressed again after a failure keeps its key", async name => {
  await press(name, 1);
  await press(name, 2);
  expect(keys()[1]).toBe(keys()[0]);
});

it("a start after a stop is a new command, and a failed unlock is still the same one", async () => {
  await press("Resume", 1);
  await press("Unlock door", 2);
  await press("Pause", 3);
  await press("Resume", 4);
  await press("Unlock door", 5);
  expect(keys()[3]).not.toBe(keys()[0]);
  expect(keys()[4]).toBe(keys()[1]);
});
