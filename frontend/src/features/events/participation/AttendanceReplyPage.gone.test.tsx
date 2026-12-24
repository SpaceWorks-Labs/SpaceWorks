import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { AttendanceReplyPage } from "./AttendanceReplyPage";

vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(),
  memberRequest: vi.fn(async () => ({ event_id: 4, event_title: "Open Day", starts_at: "2027-01-01T10:00:00Z",
    registration_id: 2, answer: "yes", note: "", replied_at: null, effect: "none", free_on_no: true, place_held: false })) }));

it("says the place is gone and offers no answer", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/4/attendance"]}>
    <Routes><Route path="/m/:slug/events/:eventId/attendance" element={<AttendanceReplyPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/You no longer have a place at this event/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Yes, I'm coming" })).not.toBeInTheDocument();
  expect(screen.queryByText("You answered: still coming.")).not.toBeInTheDocument();
});
