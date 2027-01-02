// line-web-03-r2 F5 (P7-F9): the settings PATCH carries the version it read; a 409 `stale_version` keeps the edits.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api";
import type { Programme } from "./api";
import { ProgrammeSettings } from "./ProgrammeSettings";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: request }));

const programme = (over: Partial<Programme> = {}): Programme => ({ id: 9, organization: 3, organization_slug: "guild", makerspace: 7, name: "Student ID", slug: "student-id", description: "For students",
  status: "draft", registration_open: false, requires_approval: true, id_prefix: "STU", next_sequence: 1, validity_mode: "none", valid_until: null, validity_days: null, photo_mode: "optional",
  form_schema: [], public_verify: false, email_daily_cap: 50, counts: { all: 0, pending: 0, approved: 0, rejected: 0, revoked: 0 }, can_manage: true,
  created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", version: "v1", ...over });

let bodies: Array<Record<string, unknown>>;
beforeEach(() => { bodies = []; request.mockReset(); });

it("sends the version, and on a stale save keeps the person's edits on top of the latest settings", async () => {
  const theirs = programme({ description: "Changed by someone else", version: "v2" });
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
    bodies.push(body);
    if (body.version === "v1") throw new StructuredApiError(409, { code: "stale_version", detail: "Changed.", current: theirs });
    return { ...theirs, ...body, version: "v3" };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><ProgrammeSettings programme={programme()} /></QueryClientProvider>);

  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "My new name" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Someone else saved these settings while you were editing.");
  expect(bodies[0]).toEqual({ name: "My new name", version: "v1" });
  expect(screen.getByLabelText("Name")).toHaveValue("My new name");
  expect(screen.getByLabelText("Description (shown on the join page)")).toHaveValue("Changed by someone else");

  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[1]).toEqual({ name: "My new name", version: "v2" });
  expect(await screen.findByText("Saved.")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("a programme read without a version PATCHes as before", async () => {
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
    return programme({ name: "Other", version: undefined });
  });
  render(<QueryClientProvider client={new QueryClient()}><ProgrammeSettings programme={programme({ version: undefined })} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Other" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() => expect(bodies).toEqual([{ name: "Other" }]));
});
