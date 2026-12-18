import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { publicV1Request } from "../../../lib/api";
import type { AccountProfile } from "../accountProfileTypes";
import { ActivitySection } from "./ActivitySection";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), publicV1Request: vi.fn(),
}));

it("keeps the activity section and its requests off when only an activity family is enabled", () => {
  const profile = {
    handle: "maker", audience: "member", shown: {}, github_username: "maker", github_verified: true,
    activity_shown: { activity_graph: false, speaking: true, machine_activity: false, bookings: false, loans: false },
  } as AccountProfile;
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><ActivitySection profile={profile} /></MemoryRouter></QueryClientProvider>);
  expect(publicV1Request).not.toHaveBeenCalled();
  expect(screen.queryByRole("region", { name: "Activity" })).toBeNull();
});
