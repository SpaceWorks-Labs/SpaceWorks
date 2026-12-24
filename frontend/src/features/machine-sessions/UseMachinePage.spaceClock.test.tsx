/** Decision 2306: "Space closes" is the space's closing time, so it reads on the space's clock, naming the zone when it
 *  is not the reader's. Pacific/Chatham is nobody's reader zone here, so the old reader-clock text differed. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { UseMachinePage } from "./UseMachinePage";

const api = vi.hoisted(() => ({ fetchSessionPreview: vi.fn(), startSession: vi.fn(), stopSession: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), ...api }));
vi.mock("../machine-jobs/MemberJobsShell", () => ({ MemberJobsShell: ({ children }: { children: (context: object) => ReactNode }) => <>{children({
  slug: "lab", makerspaceId: 1, ready: true, bootstrapError: false, features: [], path: (part = "") => `/m/lab/${part}`, timeZone: "Pacific/Chatham" })}</> }));

it("shows when the space closes on the space's clock", async () => {
  api.fetchSessionPreview.mockResolvedValue({ machine_id: 3, machine_name: "Laser A", machine_type_name: "Laser cutter", machine_status: "idle",
    billing: false, rate: null, digest: "abc", max_minutes: 240, closes_at: "2027-04-04T20:15:00Z", can_start: true, refusal: null, live_session: null });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/machines/3/use"]}><Routes>
      <Route path="/m/:slug/machines/:machineId/use" element={<UseMachinePage />} />
    </Routes></MemoryRouter></QueryClientProvider>);
  // After the April clock change the space is at +12:45: 20:15Z is 09:00 on the 5th.
  expect(await screen.findByText(/Apr 5, 2027,? 9:00\sAM GMT\+12:45/)).toBeVisible();
});
