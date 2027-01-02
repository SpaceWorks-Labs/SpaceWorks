import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { PersonalInbox } from "./PersonalInbox";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest, staffRequest: vi.fn(), getAccessToken: () => null }));

describe("member inbox", () => {
  it("uses the member API, shows unread state and refreshes after acknowledging a row", async () => {
    let read = false;
    memberRequest.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (options?.method === "POST") { read = true; return {}; }
      if (path.endsWith("/unread-count")) return { count: read ? 0 : 1 };
      return { count: 1, next: null, previous: null, results: [{ id: 1, feature: "bookings", event: "confirmed",
        title: "Your booking", summary: "Confirmed", link: "/m/local/member",
        created_at: "2026-10-11T00:00:00Z", read_at: read ? "2026-10-11T00:01:00Z" : null }] };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const rendered = render(<QueryClientProvider client={client}><MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
    try {
      fireEvent.click(await screen.findByRole("button", { name: "Mark read" }));
      await waitFor(() => expect(screen.getByText("(0 unread)")).toBeVisible());
      expect(memberRequest).toHaveBeenCalledWith("/notifications/inbox/7/1/read", { method: "POST" });
      expect(screen.queryByRole("button", { name: "Mark read" })).not.toBeInTheDocument();
    } finally { rendered.unmount(); client.clear(); memberRequest.mockReset(); }
  });

  it("says the member is caught up once, as the blocked Mark all read reason", async () => {
    memberRequest.mockImplementation(async (path: string) => path.endsWith("/unread-count") ? { count: 0 }
      : path.endsWith("/families") ? { families: [] } : { count: 0, next: null, previous: null, results: [] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const rendered = render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/?inbox=unread"]}><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
    try {
      expect(await screen.findByText("No unread notifications.")).toBeVisible();
      const mark = screen.getByRole("button", { name: "Mark all read" });
      expect(mark).toHaveAttribute("aria-disabled", "true");
      expect(mark).toHaveAccessibleDescription("You're all caught up.");
      expect(screen.getAllByText("You're all caught up.")).toHaveLength(1);
      fireEvent.click(mark);
      expect(memberRequest.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([]);
    } finally { rendered.unmount(); client.clear(); memberRequest.mockReset(); }
  });

  it("marks only the selected family and refreshes the global unread count", async () => {
    let unread = 2;
    const locale = i18n.locale;
    i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Bookings")]: "Réservations" } });
    memberRequest.mockImplementation(async (path: string, options?: RequestInit) => {
      if (options?.method === "POST") { unread -= 1; return { updated: 1 }; }
      if (path.endsWith("/unread-count")) return { count: unread };
      if (path.endsWith("/families")) return { families: ["bookings", "events"] };
      return { count: 0, next: null, previous: null, results: [] };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const rendered = render(<QueryClientProvider client={client}><MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
    try {
      expect(await screen.findByText("(2 unread)")).toBeVisible();
      fireEvent.click(await screen.findByRole("button", { name: "Filters" }));
      fireEvent.click(await screen.findByRole("button", { name: "Réservations" }));
      fireEvent.click(screen.getByRole("button", { name: "Show results" }));
      fireEvent.click(screen.getByRole("button", { name: "Mark Réservations read" }));
      expect(await screen.findByText("(1 unread)")).toBeVisible();
      expect(memberRequest.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([
        ["/notifications/inbox/7/read-all?feature=bookings", { method: "POST" }],
      ]);
    } finally { rendered.unmount(); client.clear(); memberRequest.mockReset(); i18n.activate(locale); }
  });

  it.each(["//external.test", "/\\external.test", "/\t/external.test", "/\n/external.test", "/\x7fpath"])(
    "does not render a browser-normalized unsafe link %j", async (link) => {
      memberRequest.mockImplementation(async (path: string) => path.endsWith("/unread-count") ? { count: 0 } : {
        count: 1, next: null, previous: null, results: [{ id: 1, feature: "events", event: "published", link,
          title: "Event", summary: "Summary", read_at: "2026-10-11T00:01:00Z", created_at: "2026-10-11T00:00:00Z" }],
      });
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const rendered = render(<QueryClientProvider client={client}><MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
      try {
        await screen.findByText("Summary");
        expect(screen.queryByRole("link", { name: "Open" })).not.toBeInTheDocument();
      } finally { rendered.unmount(); client.clear(); memberRequest.mockReset(); }
    },
  );

  it("sizes pagination from the server page, not an assumed 24", async () => {
    memberRequest.mockImplementation(async (path: string) => path.endsWith("/unread-count") ? { count: 0 } : {
      count: 30, next: "https://api.test/?page=2", previous: null,
      results: Array.from({ length: 10 }, (_, id) => ({ id, feature: "events", event: "published", link: "/x",
        title: `Row ${id}`, summary: "", read_at: "2026-10-11T00:01:00Z", created_at: "2026-10-11T00:00:00Z" })),
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const rendered = render(<QueryClientProvider client={client}><MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
    try {
      expect(await screen.findByText("Page 1 of 3")).toBeVisible();
      expect(screen.getByText("1–10 of 30")).toBeVisible();
    } finally { rendered.unmount(); client.clear(); memberRequest.mockReset(); }
  });
});
