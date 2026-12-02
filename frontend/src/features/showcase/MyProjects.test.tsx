import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MyProjects } from "./MyProjects";
import type { ShowcaseProject } from "./types";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../lib/api")>("../../lib/api")), memberRequest }));

const person = (id: number, name: string) => ({ account_id: id, display_name: name, handle: name.toLowerCase(), avatar_url: null });
const project = (over: Partial<ShowcaseProject> = {}): ShowcaseProject => ({
  id: 1, title: "Robot arm", subtitle: "", description: "", tags: [], links: [], public_visible: false, status: "in_progress",
  started_on: null, finished_on: null, image_url: null, gallery: [], owner: person(9, "Ada"), teammates: [person(5, "Grace")], is_owner: true, ...over,
});
let rows: ShowcaseProject[] = [];
const calls = () => memberRequest.mock.calls.map(([path, init]) => `${init?.method ?? "GET"} ${path}`);
const bodyOf = (match: string) => JSON.parse(memberRequest.mock.calls.find(([path, init]) => `${init?.method ?? "GET"} ${path}` === match)![1].body);

beforeEach(() => {
  memberRequest.mockReset();
  rows = [];
  memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (path === "/member/project-notices") return { invites: [], added: [], blocks: [] };
    if (method === "GET" && path.startsWith("/member/projects/teammate-search")) return { results: [person(7, "Gracie")] };
    if (method === "GET" && path.startsWith("/member/projects")) return { count: rows.length, next: null, previous: null, results: rows };
    if (path === "/member/profile/image") return { object_key: "member/1/up.png", url: "https://storage.test/up", method: "PUT", headers: {} };
    if (method === "POST" && path === "/member/projects") { const made = project({ id: 2, teammates: [], ...JSON.parse(String(init?.body)) }); rows = [made]; return made; }
    return project();
  });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 200 })));
});

const open = async (selfId = 9) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter><MyProjects selfId={selfId} /></MemoryRouter></QueryClientProvider>);
  return screen.findByRole("button", { name: "Add a project" });
};
const editRow = async () => { fireEvent.click(await screen.findByRole("button", { name: "Edit Robot arm" })); return screen.findByRole("dialog"); };

describe("project editor", () => {
  it("creates a draft and blocks links that are not http or https", async () => {
    fireEvent.click(await open());
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Project title"), { target: { value: "Lamp" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add link" }));
    fireEvent.change(within(dialog).getByLabelText("Link label"), { target: { value: "Code" } });
    fireEvent.change(within(dialog).getByLabelText("Link URL"), { target: { value: "javascript:alert(1)" } });
    expect(within(dialog).getByRole("alert")).toHaveTextContent("http or https");
    expect(within(dialog).getByRole("button", { name: "Create project" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Link URL"), { target: { value: "http://example.test/x" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(calls()).toContain("POST /member/projects"));
    expect(bodyOf("POST /member/projects")).toMatchObject({ title: "Lamp", public_visible: false, links: [{ label: "Code", url: "http://example.test/x" }] });
    // After the first save the images and teammates sections appear.
    expect(await within(dialog).findByText("Banner image")).toBeInTheDocument();
  });

  it("publishes a draft through PATCH", async () => {
    rows = [project()];
    await open();
    const dialog = await editRow();
    fireEvent.click(within(dialog).getByRole("checkbox", { name: /Published/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save project" }));
    await waitFor(() => expect(calls()).toContain("PATCH /member/projects/1"));
    expect(bodyOf("PATCH /member/projects/1")).toMatchObject({ public_visible: true, status: "in_progress" });
  });

  it("lets the owner add and remove a teammate", async () => {
    rows = [project()];
    await open();
    const dialog = await editRow();
    fireEvent.change(within(dialog).getByLabelText("Add a teammate by name or handle"), { target: { value: "gra" } });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Add Gracie" }));
    await waitFor(() => expect(calls()).toContain("POST /member/projects/1/teammates"));
    expect(bodyOf("POST /member/projects/1/teammates")).toEqual({ account_id: 7 });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove Grace" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/projects/1/teammates/5"));
  });

  it("gives a teammate Leave instead of delete and team management", async () => {
    rows = [project({ is_owner: false, owner: person(3, "Owen"), teammates: [person(9, "Ada")] })];
    await open(9);
    expect(screen.getByText("Teammate")).toBeInTheDocument();
    const dialog = await editRow();
    expect(within(dialog).queryByRole("button", { name: "Delete project" })).toBeNull();
    expect(within(dialog).queryByLabelText("Add a teammate by name or handle")).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Leave project" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/projects/1/teammates/9"));
  });

  it("uploads a banner and a captioned gallery image through the member presign", async () => {
    rows = [project()];
    await open();
    const dialog = await editRow();
    const file = new File(["x"], "pic.png", { type: "image/png" });
    fireEvent.change(within(dialog).getByLabelText("Upload banner"), { target: { files: [file] } });
    await waitFor(() => expect(calls()).toContain("PUT /member/projects/1/banner"));
    expect(bodyOf("PUT /member/projects/1/banner")).toEqual({ object_key: "member/1/up.png" });
    fireEvent.change(within(dialog).getByLabelText("Caption for the next image"), { target: { value: "Top view" } });
    fireEvent.change(within(dialog).getByLabelText("Add gallery image"), { target: { files: [file] } });
    await waitFor(() => expect(calls()).toContain("POST /member/projects/1/gallery"));
    expect(bodyOf("POST /member/projects/1/gallery")).toEqual({ object_key: "member/1/up.png", caption: "Top view" });
    expect(calls()).toContain("POST /member/profile/image");
  });

  it("removes a gallery image and the owner can delete after confirming", async () => {
    rows = [project({ gallery: [{ id: 4, image_url: "https://img.test/g.png", caption: "Side" }] })];
    await open();
    const dialog = await editRow();
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove image: Side" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/projects/1/gallery/4"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete project" }));
    await waitFor(() => expect(screen.getAllByRole("dialog")).toHaveLength(2));
    fireEvent.click(within(screen.getAllByRole("dialog")[1]).getByRole("button", { name: "Delete project" }));
    await waitFor(() => expect(calls()).toContain("DELETE /member/projects/1"));
  });
});
