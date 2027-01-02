import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { CollaborationInbox } from "./CollaborationInbox";
import { EventCollaborators } from "./EventCollaborators";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./EventPartnerPickers", () => ({ PartnerMakerspacePicker: ({ helper }: { helper: string }) => <p>{helper}</p> }));

const row = (status: string) => ({ id: 7, event_id: 3, event_title: "Solder night", starts_at: "2027-03-02T18:00:00Z",
  ends_at: "2027-03-02T20:00:00Z", host_name: "Host Lab", host_slug: "host", status, created_at: "", responded_at: null });
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");

function mount(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => staffRequest.mockReset());

// persona-fx-events F13: an accepted partner can leave, after confirming, through the same answer route.
it("offers Stop collaborating on an accepted invitation and sends a decline after confirmation", async () => {
  staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
    Promise.resolve(init?.method === "POST" ? { ...row("declined") } : [row("accepted")]));
  mount(<CollaborationInbox makerspaceId={2} />);
  const leave = await screen.findByRole("button", { name: "Stop collaborating" });
  expect(leave).not.toHaveAttribute("aria-disabled");
  fireEvent.click(leave);
  const dialog = await screen.findByRole("dialog", { name: "Stop co-hosting Solder night?" });
  expect(within(dialog).getByText(/Host Lab is told/)).toBeVisible();
  expect(writes()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "Stop collaborating" }));
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(writes()[0][0]).toBe("/admin/event-collaborations/7/respond/");
  expect(JSON.parse(writes()[0][1].body as string)).toEqual({ accept: false });
});

it("keeps Accept and Decline for an open invitation and offers no leave on a declined one", async () => {
  staffRequest.mockResolvedValue([row("invited"), { ...row("declined"), id: 8, event_title: "Laser intro" }]);
  mount(<CollaborationInbox makerspaceId={2} />);
  expect(await screen.findByRole("button", { name: /^Accept/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Decline/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop collaborating" })).toBeNull();
});

it("the host's invite help no longer promises more than the invitation does", async () => {
  staffRequest.mockResolvedValue([]);
  mount(<EventCollaborators makerspaceId={2} eventId={3} />);
  expect(await screen.findByText(/its event managers get a notice/)).toBeInTheDocument();
});

it("P5-F5: Accept and Decline name the event, so a list of invitations is not 'Accept, Accept, Accept'", async () => {
  staffRequest.mockResolvedValue([row("invited"), { ...row("invited"), id: 8, event_title: "Laser intro" }]);
  mount(<CollaborationInbox makerspaceId={2} />);
  expect(await screen.findByRole("button", { name: "Accept Solder night" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Decline Laser intro" })).toBeInTheDocument();
});
