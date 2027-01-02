import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import type { Makerspace } from "../panels/shared";
import { AreasStep } from "./AreasStep";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const keys = ["inventory", "machines", "events", "bookings", "membership", "payments", "reports", "chat"];
const rows = (on: string[], limited: string[] = []) => ({ areas: keys.map(key => ({ key, on: on.includes(key), needs_administrator: limited.includes(key) })) });
const saved = vi.fn();
const posts = () => request.mock.calls.filter(([, options]) => options?.method === "POST").map(([, options]) => JSON.parse(String(options?.body)));

function show(first: ReturnType<typeof rows> & { open_work?: Record<string, number> } = rows(["inventory"])) {
  request.mockImplementation(async (_path, options) => (options?.method === "POST" ? rows(JSON.parse(String(options.body)).areas) : first) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AreasStep makerspace={{ id: 7, name: "Lab" } as Makerspace} onSaved={saved} /><button type="submit" form="first-run-step">Save and continue</button></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); saved.mockReset(); });

it("lists eight areas with one line each and no purge button (persona-fx-setup F1)", async () => {
  show();
  expect(await screen.findAllByRole("checkbox")).toHaveLength(8);
  expect(screen.getByRole("checkbox", { name: /Inventory and lending/ })).toBeChecked();
  expect(screen.queryByRole("button", { name: /purge/i })).toBeNull();
});

it("saves the ticked areas in one request and moves on", async () => {
  show();
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Membership/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
  expect(posts()).toEqual([{ areas: ["inventory", "membership"], shown: ["inventory"] }]);
});

it("does not offer an area only the platform administrator may add", async () => {
  show(rows([], ["events"]));
  expect(await screen.findByRole("checkbox", { name: /Events/ })).toBeDisabled();
  expect(screen.getByText("Only the platform administrator can switch this on.")).toBeVisible();
});

it("asks before staff limited to part of the members see everyone", async () => {
  show(rows(["membership"]));
  const box = await screen.findByRole("checkbox", { name: /^Membership/ });
  request.mockRejectedValueOnce(new StructuredApiError(409, { code: "staff_limits_confirmation_required", detail: "Asha will see every member.", staff_limits: { units: ["Asha"] } }));
  fireEvent.click(box);
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  fireEvent.click(await screen.findByRole("button", { name: "Switch off and save" }));
  const dialog = await screen.findByRole("dialog", { name: "Let limited staff see every member?" });
  expect(saved).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save areas" }));
  await waitFor(() => expect(saved).toHaveBeenCalled());
  expect(posts().at(-1)).toEqual({ areas: [], shown: ["membership"], confirm_staff_limits: true, staff_limits_shown: { units: ["Asha"] } });
});

it("asks, naming the area, before one that is on goes off (persona-fx-setup-r3 F2)", async () => {
  show(rows(["inventory", "events"]));
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Events/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  const dialog = await screen.findByRole("dialog", { name: "Switch off Events?" });
  expect(posts()).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(posts()).toEqual([]);
  expect(screen.getByRole("checkbox", { name: /^Events/ })).not.toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  fireEvent.click(await screen.findByRole("button", { name: "Switch off and save" }));
  await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
  expect(posts()).toEqual([{ areas: ["inventory"], shown: ["inventory", "events"] }]);
});

it("shows what somebody else switched on, keeps the own tick, and saves both (persona-fx-setup-r3 F2)", async () => {
  let current = ["inventory"];
  show();
  request.mockImplementation(async (_path, options) => {
    if (options?.method !== "POST") return rows(current) as never;
    const sent = JSON.parse(String(options.body));
    if (String(sent.shown) !== String(current)) throw new StructuredApiError(409, { code: "stale_version", detail: "Someone changed the areas." });
    current = sent.areas;
    return rows(current) as never;
  });
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Reports/ }));
  current = ["inventory", "events"];
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  expect(await screen.findByText(/Someone changed this while you were editing.*latest version is loaded now/)).toBeVisible();
  await waitFor(() => expect(screen.getByRole("checkbox", { name: /^Events/ })).toBeChecked());
  expect(screen.getByRole("checkbox", { name: /^Reports/ })).toBeChecked();
  expect(saved).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
  expect(current).toEqual(["inventory", "events", "reports"]);
});

it("names what is still open before its area goes off (decision 2405)", async () => {
  show({ ...rows(["inventory", "bookings"]), open_work: { loans: 4, bookings: 2, event_places: 0, machine_jobs: 0, shop_orders: 0 } });
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Bookings/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save and continue" }));
  const dialog = await screen.findByRole("dialog", { name: "Switch off Bookings?" });
  expect(dialog).toHaveTextContent("2 bookings are still open. Members can no longer see them while bookings are off.");
  expect(dialog).not.toHaveTextContent("loans are still out");
});
