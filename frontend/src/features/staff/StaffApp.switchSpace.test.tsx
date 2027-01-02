import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { releaseUnsavedWork, useUnsavedWork } from "../../lib/unsavedWork";
import { guardedRouter } from "../../test/guardedRouter";
import { StaffApp } from "./StaffApp";

// leave-guard-r2 F1: the real session hook; only the server, the shell and the page are stand-ins.
const api = vi.hoisted(() => ({ fetchMe: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), ...api, refreshAccessToken: () => Promise.resolve(true) }));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central", makerspaceId: null }) }));
vi.mock("../../lib/useLiveUpdates", () => ({ useLiveUpdates: () => undefined }));
vi.mock("./StaffShell", () => ({ StaffShell: ({ activeMakerspace, setSelected, children }: { activeMakerspace?: { name: string }; setSelected: (id: number | null) => void; children: React.ReactNode }) => <>
  <h1>In {activeMakerspace?.name}</h1><button onClick={() => setSelected(2)}>To B</button><button onClick={() => setSelected(null)}>All spaces</button>{children}</> }));
vi.mock("./StaffTabContent", () => ({ StaffTabContent: function Page() {
  const [text, setText] = useState("");
  useUnsavedWork(text !== "");
  return <label>Notes<input value={text} onChange={event => setText(event.target.value)} /></label>;
} }));
const spaces = [{ id: 1, slug: "a", name: "Space A", enabled_modules: ["inventory"], enabled_features: ["loans.enabled"] }, { id: 2, slug: "b", name: "Space B", enabled_modules: ["inventory"], enabled_features: ["loans.enabled"] }];
const actions = ["view_inventory", "edit_inventory", "manage_makerspace"];
const person = { id: 1, username: "pat", role: "member", is_superuser: false, staff_roles: spaces.map(makerspace => ({ makerspace, role_name: "Space Manager" })), makerspaces: spaces.map(({ id, slug }) => ({ id, slug, role_name: "Space Manager", actions })) };
const superadmin = { id: 2, username: "root", role: "superadmin", is_superuser: true, staff_roles: [], makerspaces: [], superadmin_actions: actions };

function open(user: object, url: string) {
  api.fetchMe.mockResolvedValue(user);
  api.staffRequest.mockImplementation(async (path: string) => path === "/admin/makerspaces" ? spaces : path === "/recovery" ? { mode: "normal" } : { count: 0, results: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { router, ui } = guardedRouter(<StaffApp />, [url]);
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return router;
}
beforeEach(() => { localStorage.clear(); sessionStorage.clear(); });
afterEach(async () => { releaseUnsavedWork(); await new Promise(done => setTimeout(done, 520)); });

it.each([["a person's console", person, "/m/a/admin/inventory", "To B", "In Space B"],
  ["the platform console", superadmin, "/admin/inventory?context=platform&for_space=a", "To B", "In Space B"],
  ["the platform console, to all spaces", superadmin, "/admin/inventory?context=platform&for_space=a", "All spaces", "Choose a makerspace to operate"],
])("%s asks before the space changes, and keeps space and text on Keep editing", async (_name, user, url, button, after) => {
  const router = open(user, url);
  await screen.findByRole("heading", { name: "In Space A" });
  const before = router.state.location.pathname + router.state.location.search;
  fireEvent.change(await screen.findByLabelText("Notes"), { target: { value: "typed" } });
  fireEvent.click(screen.getByRole("button", { name: button }));
  await screen.findByRole("dialog", { name: "Leave without saving?" });
  await new Promise(done => setTimeout(done, 100));
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("heading", { name: "In Space A" })).toBeVisible();
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
  expect(router.state.location.pathname + router.state.location.search).toBe(before);
  fireEvent.click(screen.getByRole("button", { name: button }));
  fireEvent.click(await screen.findByRole("button", { name: "Leave page" }));
  expect(await screen.findByRole("heading", { name: after })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("switches at once when nothing was typed", async () => {
  open(person, "/m/a/admin/inventory");
  await screen.findByRole("heading", { name: "In Space A" });
  fireEvent.click(screen.getByRole("button", { name: "To B" }));
  expect(await screen.findByRole("heading", { name: "In Space B" })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});
