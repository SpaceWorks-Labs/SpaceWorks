import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { MyProjects } from "./MyProjects";
import type { ProjectNotices } from "./noticesApi";
import type { ShowcaseProject } from "./types";
import { ownStatus } from "../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../lib/api")>("../../lib/api")), memberRequest }));

const person = (id: number, name: string) => ({ account_id: id, display_name: name, handle: name.toLowerCase(), avatar_url: null });
const project = (over: Partial<ShowcaseProject> = {}): ShowcaseProject => ({
  id: 1, title: "Robot arm", subtitle: "", description: "", tags: [], links: [], public_visible: true, status: "in_progress",
  started_on: null, finished_on: null, image_url: null, gallery: [], owner: person(9, "Ada"), teammates: [], is_owner: true, ...over,
});
const empty: ProjectNotices = { invites: [], added: [], blocks: [] };
let notices: ProjectNotices = empty;
let rows: ShowcaseProject[] = [];
const calls = () => memberRequest.mock.calls.map(([path, init]) => `${init?.method ?? "GET"} ${path}`);

beforeEach(() => {
  memberRequest.mockReset();
  notices = empty;
  rows = [];
  memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (path === "/member/project-notices" && method === "GET") return notices;
    if (path.startsWith("/member/project-notices")) return undefined;
    if (path === "/member/projects/1/invitations" && method === "GET") return [];
    if (method === "GET" && path.startsWith("/member/projects/teammate-search")) return { results: [person(7, "Gracie")] };
    if (method === "GET" && path.startsWith("/member/projects")) return { count: rows.length, next: null, previous: null, results: rows };
    return project();
  });
});

const open = async (selfId: number | null = 5) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter><MyProjects selfId={selfId} /></MemoryRouter></QueryClientProvider>);
  return screen.findByRole("button", { name: "Add a project" });
};

describe("project notices", () => {
  it("shows nothing when there are no notices", async () => {
    await open();
    await waitFor(() => expect(calls()).toContain("GET /member/project-notices"));
    expect(screen.queryByRole("region", { name: "Project notices" })).toBeNull();
  });

  it("says who added you, lets you view the project and dismiss the notice", async () => {
    rows = [project({ id: 3, title: "Lamp", is_owner: false })];
    notices = { ...empty, added: [{ project_id: 3, title: "Lamp", added_by: 9, added_by_name: "Ada", added_at: "2026-11-01T10:00:00Z" }] };
    await open();
    const box = await screen.findByRole("region", { name: "Project notices" });
    expect(within(box).getByText("Ada added you to Lamp")).toBeInTheDocument();
    fireEvent.click(within(box).getByRole("button", { name: "View Lamp" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(within(box).getByRole("button", { name: "Dismiss these notices" }));
    await waitFor(() => expect(calls()).toContain("POST /member/project-notices"));
  });

  it("explains the block before leaving, then leaves as yourself", async () => {
    notices = { ...empty, added: [{ project_id: 3, title: "Lamp", added_by: 9, added_by_name: "Ada", added_at: "2026-11-01T10:00:00Z" }] };
    await open(5);
    fireEvent.click(await screen.findByRole("button", { name: "Leave Lamp" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Ada will not be able to add you to any project again until you unblock them");
    expect(calls()).not.toContain("DELETE /member/projects/3/teammates/5");
    fireEvent.click(within(dialog).getByRole("button", { name: "Leave project" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/projects/3/teammates/5"));
  });

  it("lists blocks and unblocks by owner id", async () => {
    notices = { ...empty, blocks: [{ owner_id: 9, owner_name: "Ada", created_at: "2026-11-01T10:00:00Z" }] };
    await open();
    expect(await screen.findByText("Blocked from adding you")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Unblock Ada" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/project-notices/blocks/9"));
  });

  it("accepts a minor's invitation and shows the guardian-consent refusal", async () => {
    notices = { ...empty, invites: [{ project_id: 4, title: "Kite", invited_by: 9, invited_by_name: "Ada", created_at: "2026-11-01T10:00:00Z" }] };
    await open();
    expect(await screen.findByText(/Accepting also needs your guardian/)).toBeInTheDocument();
    memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST" && path === "/member/project-notices/invites/4") {
        throw new StructuredApiError(400, { detail: "A guardian's consent is needed first.", code: "guardian_consent_required" });
      }
      if (path === "/member/project-notices") return notices;
      return { count: 0, next: null, previous: null, results: [] };
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept invitation to Kite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("guardian's consent is needed first");
  });

  it("declining an invitation warns about the block and calls DELETE", async () => {
    notices = { ...empty, invites: [{ project_id: 4, title: "Kite", invited_by: 9, invited_by_name: "Ada", created_at: "2026-11-01T10:00:00Z" }] };
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Decline invitation to Kite" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("until you unblock them");
    fireEvent.click(within(dialog).getByRole("button", { name: "Decline invitation" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/project-notices/invites/4"));
  });
});

describe("teammate picker owner messages", () => {
  const openEditor = async () => {
    rows = [project()];
    await open(9);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Robot arm" }));
    await screen.findByRole("dialog");
    fireEvent.change(screen.getByLabelText("Add a teammate by name or handle"), { target: { value: "gra" } });
    return screen.findByRole("button", { name: "Add Gracie" });
  };
  const failAdd = (error: StructuredApiError, saved?: ShowcaseProject) => {
    const base = memberRequest.getMockImplementation()!;
    memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST" && path === "/member/projects/1/teammates") { if (saved) return saved; throw error; }
      return base(path, init);
    });
  };

  it("explains the hourly limit", async () => {
    const add = await openEditor();
    failAdd(new StructuredApiError(429, { detail: "You are adding people too quickly; try again later." }));
    fireEvent.click(add);
    expect(await screen.findByText(/up to 20 people an hour/)).toBeInTheDocument();
  });

  it("explains the generic refusal that covers a block", async () => {
    const add = await openEditor();
    failAdd(new StructuredApiError(400, { account_id: ["That person cannot be added."] }));
    fireEvent.click(add);
    expect(await screen.findByText(/declined an invitation/)).toBeInTheDocument();
  });

  it("says an invitation was sent when the person is not on the project yet", async () => {
    const add = await openEditor();
    failAdd(new StructuredApiError(400, {}), project()); // saved project without the new teammate
    fireEvent.click(add);
    await waitFor(() => expect(ownStatus()).toHaveTextContent("Invitation sent"));
  });
});
