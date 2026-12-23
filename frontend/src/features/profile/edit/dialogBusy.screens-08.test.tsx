import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AccountProfile } from "../accountProfileTypes";
import { AchievementsEditor } from "./AchievementsEditor";
import { TimelineEntryForm } from "./TimelineEntryForm";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: request }));

it("keeps the timeline dialog open on Escape while it saves (screens-08 F22)", () => {
  const onCancel = vi.fn();
  const form = (pending: boolean) => <TimelineEntryForm kind="experience" pending={pending} error={null} onCancel={onCancel} onSave={vi.fn()} />;
  const view = render(form(true));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(onCancel).not.toHaveBeenCalled();
  view.rerender(form(false));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(onCancel).toHaveBeenCalledOnce();
});

it("keeps the achievement dialog open on Escape while it saves (screens-08 F22)", async () => {
  request.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(() => undefined) : Promise.resolve([]));
  const profile = { achievements: { verified: [] } } as unknown as AccountProfile;
  render(<QueryClientProvider client={new QueryClient()}><AchievementsEditor profile={profile} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: /Add an achievement/ }));
  fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "First prize" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByRole("button", { name: "Saving…" });
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeVisible();
});
