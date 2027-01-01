import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../../test/axe";
import { MyWorkOrders } from "./MyWorkOrders";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const order = (id: number, title: string, status: string, my_moves: string[]) =>
  ({ id, subject_label: "Laser A", title, status, due_on: null, takes_machine_down: false, my_moves });
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MyWorkOrders makerspaceId={4} /></QueryClientProvider>);
const row = (title: string) => within(screen.getByText(title).closest("li")!);
const posts = () => api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");

beforeEach(() => { api.staffRequest.mockReset(); });

it("offers exactly the steps the server says it accepts", async () => {
  api.staffRequest.mockResolvedValue(page([
    order(1, "Replace belt", "in_progress", ["cancelled", "done", "on_hold"]),
    order(2, "Level the bed", "on_hold", ["cancelled", "in_progress"]),
    order(3, "Old cutter", "in_progress", ["cancelled", "on_hold"]),
  ]));
  const { container } = show();
  await screen.findByText("Replace belt");
  expect(row("Replace belt").getByRole("button", { name: "Put on hold" })).toBeEnabled();
  expect(row("Replace belt").getByRole("button", { name: "Close work order" })).toBeEnabled();
  expect(row("Replace belt").queryByRole("button", { name: "Start work" })).toBeNull();
  expect(row("Level the bed").getByRole("button", { name: "Resume work" })).toBeEnabled();
  expect(row("Level the bed").queryByRole("button", { name: "Put on hold" })).toBeNull();
  expect(row("Level the bed").queryByRole("button", { name: "Close work order" })).toBeNull();
  expect(row("Old cutter").queryByRole("button", { name: "Close work order" })).toBeNull();
  await expectNoA11yViolations(container);
});

it("puts an order on hold, and says why when the server refuses", async () => {
  api.staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") throw new Error("This step was refused.");
    return page([order(1, "Replace belt", "in_progress", ["on_hold"])]);
  });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Put on hold" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This step was refused.");
  expect(posts()[0]).toEqual(["/admin/work-orders/1/status", { method: "POST", body: JSON.stringify({ status: "on_hold" }) }]);
});

it("closes an order through the Machines screen's dialog, with what was done and the parts", async () => {
  api.staffRequest.mockImplementation(async (path: string) =>
    path.includes("work-orders?") ? page([{ ...order(1, "Replace belt", "in_progress", ["done"]), space_currency: "kwd" }]) : {});
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Close work order" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Close work order" }));
  fireEvent.change(dialog.getByLabelText("What was done"), { target: { value: " New belt " } });
  fireEvent.change(dialog.getByLabelText("Parts and notes (optional)"), { target: { value: "1 belt" } });
  fireEvent.change(dialog.getByLabelText(/^Cost/), { target: { value: "5.125" } });
  fireEvent.click(dialog.getByRole("button", { name: "Close work order" }));
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(api.staffRequest.mock.calls.some(([path]) => String(path).includes("/profile"))).toBe(false);
  expect(posts()[0][0]).toBe("/admin/work-orders/1/status");
  expect(JSON.parse(String(posts()[0][1].body))).toMatchObject({ status: "done", resolution: "New belt", parts_note: "1 belt", cost: "5.125" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
