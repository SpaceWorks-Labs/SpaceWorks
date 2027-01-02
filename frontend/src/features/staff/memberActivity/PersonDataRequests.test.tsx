import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { PersonDataRequests } from "./PersonDataRequests";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const base = "/admin/makerspaces/4/members/21";
const job = { id: "j1", status: "available", created_at: "2026-03-03T10:00:00Z", expires_at: "2999-01-01T00:00:00Z" };
const show = (state: object) => {
  api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) =>
    path.endsWith("/download") ? { url: "https://files.example.test/one.zip", expires_at: "2999-01-01T00:00:00Z" } : init?.method ? {} : state);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PersonDataRequests makerspaceId={4} userId={21} /></QueryClientProvider>);
};
const posts = () => api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => [path, init.body]);
beforeEach(() => { api.staffRequest.mockReset(); });

it("asks how the request arrived before it prepares a member's export, and never offers the file", async () => {
  show({ can_download: false, can_record_erasure: true, latest: job });
  fireEvent.click(await screen.findByRole("button", { name: "Prepare this person's data export" }));
  const send = screen.getByRole("button", { name: "Prepare export" });
  expect(send).toBeDisabled();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: " By email on 3 March " } });
  fireEvent.click(send);
  await waitFor(() => expect(posts()).toEqual([[`${base}/data-export`, JSON.stringify({ reason: "By email on 3 March" })]]));
  expect(await screen.findByText("The export is being prepared.")).toBeVisible();
  expect(screen.getByText(/Staff can't open it/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Prepare download link" })).toBeNull();
});

it("records an erasure request with its reason", async () => {
  show({ can_download: false, can_record_erasure: true, latest: null });
  fireEvent.click(await screen.findByRole("button", { name: "Record an erasure request" }));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "At the desk today" } });
  fireEvent.click(screen.getByRole("button", { name: "Record request" }));
  await waitFor(() => expect(posts()).toEqual([[`${base}/erasure-request`, JSON.stringify({ reason: "At the desk today" })]]));
});

it("opens a walk-in's file to hand it over, and hides erasure where it cannot be recorded", async () => {
  show({ can_download: true, can_record_erasure: false, latest: job });
  fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByRole("link", { name: "Download ZIP" })).toHaveAttribute("href", "https://files.example.test/one.zip");
  expect(screen.queryByRole("button", { name: "Record an erasure request" })).toBeNull();
});

it("gives the operator the link to send the person while the space is paused", async () => {
  const link = "https://makers.example.test/member/your-data/4/j1";
  show({ can_download: false, can_record_erasure: false, person_link: link, latest: job });
  expect(await screen.findByRole("link", { name: link })).toHaveAttribute("href", link);
  expect(screen.getByText(/Send them this link/)).toBeVisible();
});

it("shows why the latest export was prepared", async () => {
  show({ can_download: false, can_record_erasure: false, latest_reason: "Asked by e-mail on 3 March", latest: job });
  expect(await screen.findByText("Why it was prepared: Asked by e-mail on 3 March")).toBeVisible();
});
