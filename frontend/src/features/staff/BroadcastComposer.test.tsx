import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BroadcastComposer } from "./BroadcastComposer";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest }));
beforeEach(() => { staffRequest.mockReset(); });

it("submits named segment choices and renders the eligible-recipient receipt", async () => {
  staffRequest.mockImplementation(async (path: string, options?: { method: string }) => options?.method === "POST"
    ? { recipients: 4, broadcast: { id: 1 } }
    : path.includes("recipient-preview") ? { recipients: 4, limit: 2000 }
      : { plans: [{ id: 9, name: "Workshop plan" }], machine_types: [{ id: 7, name: "Laser" }] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { unmount } = render(<QueryClientProvider client={client}><BroadcastComposer makerspaceId={2} /></QueryClientProvider>);
  try {
    await screen.findByRole("option", { name: "Workshop plan" });
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Machine access"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Room update" } });
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Meet in the annex" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Send announcement" })).toBeEnabled());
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

it("keeps sending disabled when the estimated audience exceeds the server limit", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("recipient-preview")
    ? { recipients: 2001, limit: 2000 } : { plans: [], machine_types: [] });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><BroadcastComposer makerspaceId={2} /></QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Choose a segment of at most 2,000 members.");
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Announcement" } });
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Doors close at six" } });
  expect(screen.getByRole("button", { name: "Send announcement" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Member broadcast" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(staffRequest.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([]);
});
