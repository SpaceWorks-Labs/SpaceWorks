import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BroadcastComposer } from "./BroadcastComposer";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest }));
beforeEach(() => { staffRequest.mockReset(); });

it("submits named segment choices and renders the eligible-recipient receipt", async () => {
  staffRequest.mockImplementation(async (_path: string, options?: { method: string }) => options?.method === "POST"
    ? { recipients: 4, broadcast: { id: 1 } }
    : { plans: [{ id: 9, name: "Workshop plan" }], machine_types: [{ id: 7, name: "Laser" }] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { unmount } = render(<QueryClientProvider client={client}><BroadcastComposer makerspaceId={2} /></QueryClientProvider>);
  try {
    await screen.findByRole("option", { name: "Workshop plan" });
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Machine access"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Room update" } });
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Meet in the annex" } });
    fireEvent.click(screen.getByRole("button", { name: "Send announcement" }));
    const dialog = await screen.findByRole("dialog", { name: "Send this announcement?" });
    expect(dialog).toHaveAccessibleDescription(/eligible members on the Workshop plan.*with access to Laser/);
    const posts = () => staffRequest.mock.calls.filter(([, options]) => options?.method === "POST");
    expect(posts()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Send announcement" }));
    await screen.findByText(/queued for 4 eligible members/);
    expect(posts()).toEqual([["/notifications/broadcasts/2", {
      method: "POST", body: JSON.stringify({ title: "Room update", body: "Meet in the annex", plan_id: 9, machine_type_id: 7 }),
    }]]);
  } finally { unmount(); client.clear(); }
});
