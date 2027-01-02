import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { EventSponsorsPanel } from "./EventSponsorsPanel";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn(),
}));

it("creates, edits and confirms deletion of an event sponsor using the server's latest version", async () => {
  const collection = "/admin/events/24/sponsors/";
  const track = { id: 15, name: "Woodwork", version: 1 };
  const page = (results: unknown[]) => ({ count: results.length, results, next: null, previous: null });
  let row: { id: number; event_id: number; version: number; label: string; active: boolean; track_ids: number[] } | undefined;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === "/admin/events/24/tracks/?page=1") return page([track]);
    if (path === `${collection}?page=1`) return page(row ? [row] : []);
    if (options?.method === "DELETE") {
      row = undefined;
      return undefined;
    }
    if (options?.method !== "POST" && options?.method !== "PATCH") throw new Error(`Unexpected request ${path}`);
    const data = JSON.parse(String(options.body));
    row = { id: 2, event_id: 24, version: (row?.version ?? 0) + 1,
      label: data.label, active: data.active, track_ids: data.track_ids ?? row?.track_ids ?? [] };
    return row;
  });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <EventSponsorsPanel scope={{ accountId: 1, makerspaceId: 5, eventId: 24 }} programme />
  </QueryClientProvider>);
  expect(await screen.findByText("No event sponsors yet.")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Add sponsor" }));
  fireEvent.change(screen.getByLabelText("Sponsor name"), { target: { value: "Tool Fund" } });
  fireEvent.click(await screen.findByLabelText("Woodwork"));
  fireEvent.click(screen.getByRole("button", { name: "Save sponsor" }));
  const edit = await screen.findByRole("button", { name: "Edit Tool Fund" });
  const create = vi.mocked(staffRequest).mock.calls.find(([path, opts]) => path === collection && opts?.method === "POST");
  expect(JSON.parse(String(create?.[1]?.body))).toMatchObject({ label: "Tool Fund", expected_version: 0, track_ids: [15] });

  fireEvent.click(edit);
  expect(await screen.findByLabelText("Woodwork")).toBeChecked();
  fireEvent.click(screen.getByLabelText("Active sponsor"));
  fireEvent.click(screen.getByRole("button", { name: "Save sponsor" }));
  expect(await screen.findByText("Inactive")).toBeVisible();
  await waitFor(() => expect(screen.queryByLabelText("Sponsor name")).not.toBeInTheDocument());

  fireEvent.click(screen.getByRole("button", { name: "Edit Tool Fund" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete sponsor" }));
  const confirm = await screen.findByRole("dialog", { name: "Delete sponsor" });
  expect(vi.mocked(staffRequest).mock.calls.some(([, opts]) => opts?.method === "DELETE")).toBe(false);
  fireEvent.click(within(confirm).getByRole("button", { name: "Delete sponsor" }));
  expect(await screen.findByText("No event sponsors yet.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(`${collection}2/?expected_version=2`, expect.objectContaining({
    method: "DELETE", headers: expect.objectContaining({ "Idempotency-Key": expect.any(String) }),
  }));
});
