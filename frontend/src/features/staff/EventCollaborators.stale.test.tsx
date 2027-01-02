import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./EventPartnerPickers", () => ({ PartnerMakerspacePicker: ({ onChange }: { onChange: (next: { id: number; label: string; detail: string }[]) => void }) =>
  <button type="button" onClick={() => onChange([{ id: 9, label: "Second", detail: "second" }])}>Pick Second</button> }));

import { EventCollaborators } from "./EventCollaborators";
import { renderStaffPanel, unreadGets } from "./staffPanelTestkit";

it("P5-F11: inviting sends the partner list it saw, so the server can refuse a stale replace", async () => {
  staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "PUT" ? [] : [
    { id: 1, makerspace_slug: "first", makerspace_name: "First", status: "accepted" }]));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter><EventCollaborators makerspaceId={2} eventId={3} /></MemoryRouter></QueryClientProvider>);
  await screen.findByText("(first)");
  fireEvent.click(screen.getByRole("button", { name: "Pick Second" }));
  await waitFor(() => expect(staffRequest.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
  const put = staffRequest.mock.calls.find(([, init]) => init?.method === "PUT")!;
  expect(JSON.parse(put[1].body as string)).toEqual({ slugs: ["first", "second"], expected_slugs: ["first"] });
});

it("P5-F12: the hidden Team section asks the server for nothing until it is opened", async () => {
  staffRequest.mockReset();
  staffRequest.mockResolvedValue([]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { rerender } = render(<QueryClientProvider client={client}><MemoryRouter>
    <EventCollaborators visible={false} makerspaceId={2} eventId={3} /></MemoryRouter></QueryClientProvider>);
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(staffRequest).not.toHaveBeenCalled();
  rerender(<QueryClientProvider client={client}><MemoryRouter>
    <EventCollaborators visible makerspaceId={2} eventId={3} /></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("/collaborators/")));
});

it.each(unreadGets)("screens-01a F1: a partner list that %s cannot be replaced or called empty", async (_name, get) => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(get);
  renderStaffPanel(<EventCollaborators makerspaceId={2} eventId={3} />);
  await new Promise((resolve) => setTimeout(resolve, 20));
  fireEvent.click(screen.getByRole("button", { name: "Pick Second" }));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByText("No partner makerspaces yet.")).toBeNull();
  expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT")).toEqual([]);
});
