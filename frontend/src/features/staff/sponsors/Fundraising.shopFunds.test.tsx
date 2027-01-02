import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { CampaignsEditor } from "./CampaignsEditor";
import type { StaffCampaign } from "./staffDonationsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const campaign = (extra: Partial<StaffCampaign>): StaffCampaign => ({ id: 1, kind: "campaign", name: "Laser", slug: "laser",
  description: "", goal_amount: null, currency: "inr", starts_at: null, ends_at: null, is_active: true, is_public: true,
  status: "open", ...extra });
const show = (rows: StaffCampaign[]) => render(<QueryClientProvider client={new QueryClient()}>
  <CampaignsEditor makerspaceId={1} makerspaceSlug="lab" campaigns={rows} canRecord /></QueryClientProvider>);

beforeEach(() => { staffRequest.mockReset().mockResolvedValue({}); });

it("shows the public link of an open campaign and copies it (EV-F35)", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  show([campaign({})]);
  const url = `${window.location.origin}/m/lab/donate/campaign/laser`;
  expect(screen.getByRole("link", { name: url })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  expect(await screen.findByText("Link copied")).toBeVisible();
  expect(writeText).toHaveBeenCalledWith(url);
});

it("says a campaign past its deadline ended and offers no link (EV-F40)", () => {
  show([campaign({ status: "ended" })]);
  expect(screen.getByText("Ended")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
});

it("leaves the link name to the server (EV-F34)", async () => {
  show([]);
  fireEvent.click(screen.getByRole("button", { name: "New campaign" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "ലേസർ ഫണ്ട്" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(JSON.parse(String(posts()[0][1].body))).toMatchObject({ name: "ലേസർ ഫണ്ട്", slug: "" });
});
