// screens-05-r2: with a designed ticket the facts stay readable as text (F14), and "When" names its clock (F6).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { TenantProvider } from "../../lib/tenant";
import { MemberEventTicketPage } from "./MemberEventTicketPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn(), features: [] as string[] }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.request, memberRequestBlob: mocks.blob, getAccessToken: () => "session" }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7, name: "Lab" }, features: mocks.features } }) }));
vi.mock("./eventPresentation/PhotoChoice", () => ({ PhotoChoice: () => null }));

const ticket = { registration_id: 4, status: "registered", ticket_png_available: true, attended_at: null, join_url: "https://meet.example/room",
  event: { id: 9, status: "published", title: "Workshop", description: "", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z",
    location: "Lab", public_token: "public-token", timezone_name: "Asia/Kolkata" } };

beforeEach(() => {
  mocks.features = [];
  mocks.request.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ id: 19 })
    : path.endsWith("/ticket/") ? Promise.resolve(ticket) : Promise.reject(new Error(`unexpected ${path}`)));
  mocks.blob.mockResolvedValue(new Blob(["x"], { type: "image/png" }));
  URL.createObjectURL = vi.fn(() => "blob:ticket"); URL.revokeObjectURL = vi.fn();
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={["/m/lab/member/events/4/ticket"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/events/:registrationId/ticket" element={<MemberEventTicketPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);

it("keeps the join link beside a designed ticket's picture", async () => {
  mocks.features = ["events.ticket_designs"];
  show();
  expect(await screen.findByRole("img", { name: "Your ticket for Workshop, with your check-in code" })).toBeVisible();
  expect(document.querySelector('a[href="https://meet.example/room"]')).toBeVisible();
});

it("names the clock of the event time", async () => {
  show();
  expect(await screen.findByText(/3:30\sPM GMT\+5:30/)).toBeVisible();
});
