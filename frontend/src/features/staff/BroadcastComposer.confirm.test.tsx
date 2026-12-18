import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { BroadcastComposer } from "./BroadcastComposer";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn(),
}));

it("describes the segment and sends only after confirmation", async () => {
  const result = { recipients: 4, broadcast: { id: 1 }, replayed: false };
  let finish: () => void = () => {};
  const pending = new Promise<typeof result>(resolve => { finish = () => resolve(result); });
  vi.mocked(staffRequest).mockImplementation(async (path: string, options?: RequestInit) => options?.method === "POST"
    ? pending
    : path.includes("recipient-preview") ? { recipients: path.includes("machine_type_id=7") ? 4 : 8, limit: 2000 }
      : { plans: [{ id: 9, name: "Workshop" }], machine_types: [{ id: 7, name: "Laser" }] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><BroadcastComposer makerspaceId={2} /></QueryClientProvider>);

  await screen.findByRole("option", { name: "Workshop" });
  fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
  fireEvent.change(screen.getByLabelText("Machine access"), { target: { value: "7" } });
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Room update" } });
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Meet in the annex" } });
  expect(await screen.findByText("Estimated recipients: 4 eligible members.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith("/notifications/broadcasts/2/recipient-preview?plan_id=9&machine_type_id=7");
  fireEvent.click(screen.getByRole("button", { name: "Send announcement" }));
  const dialog = await screen.findByRole("dialog", { name: "Send this announcement?" });
  expect(dialog).toHaveAccessibleDescription("This will go to eligible members on the Workshop plan and with access to Laser. Estimated recipients: 4 eligible members.");
  const posts = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "POST");
  expect(posts()).toHaveLength(0);

  fireEvent.click(within(dialog).getByRole("button", { name: "Send announcement" }));
  expect(await within(dialog).findByRole("button", { name: "Sending…" })).toBeDisabled();
  await waitFor(() => expect(posts()).toEqual([["/notifications/broadcasts/2", {
    method: "POST", body: JSON.stringify({ title: "Room update", body: "Meet in the annex", plan_id: 9, machine_type_id: 7 }),
  }]]));
  await act(async () => { finish(); });
  expect(await screen.findByText(/queued for 4 eligible members/)).toBeVisible();
});
