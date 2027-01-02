import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { DisplaysSettings } from "./DisplaysSettings";
import type { AdminDisplay } from "./api";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
vi.mock("./PublicPageSettings", () => ({ PublicPageSettings: () => null }));
vi.mock("./AnthiasSettings", () => ({ AnthiasSettings: () => null }));

const row: AdminDisplay = { id: 3, name: "Original screen", panels: ["here_now"], rotation_seconds: 15, announcement: "",
  layout: "playlist", theme: "dark", privacy: "profiles", refresh_seconds: 30, slide_seconds: {},
  player_ids: [], claimed_at: "2026-11-01T00:00:00Z", last_seen_at: null, online: false, has_link: true, url: "" };
function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <DisplaysSettings makerspaceId={5} />
  </QueryClientProvider>);
  return within(screen.getByRole("list", { name: "Paired screens" }));
}

it("preserves the screen draft as Anthias assignments refetch", async () => {
  let players: number[] = [];
  request.mockImplementation(async (path, init) => {
    if (init?.method === "PUT") { players = [1]; return { ...row, player_ids: players }; }
    if (path.endsWith("/anthias-players")) return { enabled: true, players: [{ id: 1, name: "Hall player" }] };
    return { enabled: true, displays: [{ ...row, player_ids: players }] };
  });
  const list = mount();
  fireEvent.change(await list.findByLabelText("Screen name"), { target: { value: "Edited name" } });
  fireEvent.click(await list.findByRole("checkbox", { name: "Hall player" }));
  await waitFor(() => expect(list.getByRole("checkbox", { name: "Hall player" })).toBeChecked());
  expect(list.getByLabelText("Screen name")).toHaveValue("Edited name");
});

it("places a server refusal on the refresh field and stops a locally invalid submission", async () => {
  request.mockImplementation(async (path, init) => {
    if (init?.method === "PATCH") throw new StructuredApiError(400, { refresh_seconds: ["Choose a slower refresh."] });
    if (path.endsWith("/anthias-players")) return { enabled: false, players: [] };
    return { enabled: true, displays: [row] };
  });
  const list = mount();
  const refresh = await list.findByLabelText("Refresh data every (seconds)");
  const save = list.getByRole("button", { name: "Save changes" });
  fireEvent.change(refresh, { target: { value: "5" } });
  // Blocked with a visible reason: aria-disabled, described, and a click sends nothing.
  expect(save).toHaveAttribute("aria-disabled", "true");
  expect(save).toHaveAccessibleDescription("Choose a section and check the display settings.");
  fireEvent.click(save);
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual([]);
  fireEvent.change(refresh, { target: { value: "45" } });
  expect(save).not.toHaveAttribute("aria-disabled");
  fireEvent.click(save);
  await list.findByText("Choose a slower refresh.");
  expect(refresh).toHaveAccessibleDescription(/Choose a slower refresh/);
});
