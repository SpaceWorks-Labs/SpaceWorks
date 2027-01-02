import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { AttendanceReplyPage } from "./AttendanceReplyPage";

vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(),
  memberRequest: vi.fn(async () => ({ event_id: 4, event_title: "Open Day", starts_at: "2027-01-01T10:00:00Z",
    registration_id: 2, answer: "no", note: "", replied_at: null, effect: "left_to_staff", free_on_no: true })) }));

it("lets a group booking left to the organisers change its answer", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/4/attendance"]}>
    <Routes><Route path="/m/:slug/events/:eventId/attendance" element={<AttendanceReplyPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
  expect(await screen.findByRole("button", { name: "Yes, I'm coming" })).toBeEnabled();
  expect(screen.getByText("The organisers will look at your group booking.")).toBeInTheDocument();
  expect(screen.queryByText(/your place goes to someone else/i)).not.toBeInTheDocument();
});
