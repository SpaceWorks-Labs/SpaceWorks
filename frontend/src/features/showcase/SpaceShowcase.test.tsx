import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ShowcaseModeration } from "../staff/showcase/ShowcaseModeration";
import { ProjectsGallery } from "./ProjectsGallery";
import { ShowcaseTabs } from "./ShowcaseTabs";
import { SkillsDirectory } from "./SkillsDirectory";

const { memberRequest, staffRequest } = vi.hoisted(() => ({ memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../lib/api")>("../../lib/api")), memberRequest, staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const page = <T,>(results: T[], extra = {}) => ({ count: results.length, next: null, previous: null, results, ...extra });
const ada = { membership_id: 1, display_name: "Ada", handle: "ada", avatar_url: null, skills: [{ name: "Laser cutting", level: 3 }, { name: "Woodworking", level: 1 }] };
const facets = [{ name: "Laser cutting", key: "laser cutting", members: 2, can_teach: 1 }];
const urls = () => memberRequest.mock.calls.map(([path]) => String(path));

beforeEach(() => { memberRequest.mockReset(); staffRequest.mockReset(); });

describe("skills directory", () => {
  beforeEach(() => {
    memberRequest.mockImplementation(async (path: string) => path.includes("/suggestions") ? { results: ["Laser cutting"] } : page([ada], { facets }));
  });

  it("lists self-declared skills with plain level names and no verified badge", async () => {
    wrap(<SkillsDirectory makerspaceId={4} />);
    expect(await screen.findByText("Laser cutting · Can teach")).toBeInTheDocument();
    expect(screen.getByText("Woodworking · Learning")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ada" })).toHaveAttribute("href", "/@ada");
    expect(screen.queryByText(/verified|endorsed/i)).toBeNull();
  });

  it("filters by facet, level and search, and offers suggestions from the space", async () => {
    wrap(<SkillsDirectory makerspaceId={4} />);
    await screen.findByText("Laser cutting · Can teach");
    fireEvent.click(screen.getByRole("button", { name: "Laser cutting (2)" }));
    await waitFor(() => expect(urls().some(url => url.includes("skill=laser+cutting"))).toBe(true));
    fireEvent.change(screen.getByLabelText("Level"), { target: { value: "3" } });
    await waitFor(() => expect(urls().some(url => url.includes("level=3"))).toBe(true));
    vi.useFakeTimers();
    try {
      fireEvent.change(screen.getByLabelText("Search skills or people"), { target: { value: "las" } });
      await act(async () => { await vi.advanceTimersByTimeAsync(250); });
      expect(urls()).toContain("/member/makerspaces/4/skills/suggestions?q=las");
    } finally {
      vi.useRealTimers();
    }
    fireEvent.submit(screen.getByRole("search"));
    await waitFor(() => expect(urls().some(url => url.includes("q=las") && url.includes("/skills?"))).toBe(true));
    expect(urls().every(url => url.startsWith("/member/makerspaces/4/"))).toBe(true);
  });

  it("shows an empty state and a retryable error", async () => {
    memberRequest.mockImplementation(async () => page([], { facets: [] }));
    const { unmount } = wrap(<SkillsDirectory makerspaceId={4} />);
    expect(await screen.findByText("No one has listed a skill yet.")).toBeInTheDocument();
    unmount();
    memberRequest.mockRejectedValueOnce(new Error("Server exploded"));
    wrap(<SkillsDirectory makerspaceId={5} />);
    expect(await screen.findByText("Server exploded")).toBeInTheDocument();
  });
});

describe("projects gallery", () => {
  const project = { id: 1, title: "Robot arm", subtitle: "", description: "**fast**", tags: ["cnc"], links: [{ label: "Repo", url: "https://example.test/r" }, { label: "Bad", url: "javascript:alert(1)" }],
    public_visible: true, status: "completed", started_on: null, finished_on: null, image_url: "https://img.test/b.png", gallery: [],
    owner: { display_name: "Ada", handle: "ada", avatar_url: null }, teammates: [{ display_name: "Grace", handle: null, avatar_url: null }] };

  it("filters on a project tag chip and clears that filter on a second click", async () => {
    memberRequest.mockResolvedValue(page([project]));
    wrap(<ProjectsGallery makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "cnc", pressed: false }));
    expect(await screen.findByRole("button", { name: "cnc", pressed: true })).toBeInTheDocument();
    expect(screen.getByLabelText("Tag")).toHaveValue("cnc");
    expect(urls()).toContain("/member/makerspaces/4/projects?tag=cnc&page=1");
    fireEvent.click(screen.getByRole("button", { name: "cnc", pressed: true }));
    expect(await screen.findByRole("button", { name: "cnc", pressed: false })).toBeInTheDocument();
    expect(screen.getByLabelText("Tag")).toHaveValue("");
  });

  it("renders cards safely, links to teammates with a handle and filters through the API", async () => {
    memberRequest.mockImplementation(async () => page([project]));
    wrap(<ProjectsGallery makerspaceId={4} />);
    expect(await screen.findByRole("heading", { name: "Robot arm" })).toBeInTheDocument();
    expect(screen.getByText("fast").tagName).toBe("STRONG");
    expect(screen.getByRole("link", { name: /Repo/ })).toHaveAttribute("href", "https://example.test/r");
    expect(screen.queryByRole("link", { name: /Bad/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Ada" })).toHaveAttribute("href", "/@ada");
    expect(screen.getByText("Grace").tagName).toBe("SPAN");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "completed" } });
    await waitFor(() => expect(urls().some(url => url.includes("status=completed"))).toBe(true));
  });

  it("says when nothing matches", async () => {
    memberRequest.mockImplementation(async () => page([]));
    wrap(<ProjectsGallery makerspaceId={4} />);
    expect(await screen.findByText("No projects have been shared yet.")).toBeInTheDocument();
  });
});

it("loads a hide reason only when a moderator opens it", async () => {
  staffRequest.mockImplementation(async (path: string) => path.endsWith("/hides/5") ? { reason: "Duplicate skill" }
    : page([{ ...ada, skills: [{ ...ada.skills[0], hidden: true, hide_id: 5 }] }], { facets }));
  wrap(<ShowcaseModeration makerspaceId={4} />);
  const button = await screen.findByRole("button", { name: "View hide reason for Laser cutting" });
  expect(screen.queryByText("Duplicate skill")).not.toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalledWith("/admin/makerspaces/4/showcase/hides/5");
  fireEvent.click(button);
  const dialog = await screen.findByRole("dialog", { name: "Hide reason" });
  expect(await within(dialog).findByText("Duplicate skill")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/showcase/hides/5");
});

describe("showcase tabs", () => {
  it("switches between the directory and the gallery", async () => {
    memberRequest.mockImplementation(async (path: string) => path.endsWith("/projects") || path.includes("/projects?") ? page([]) : path.includes("/suggestions") ? { results: [] } : page([ada], { facets }));
    wrap(<ShowcaseTabs makerspaceId={4} />);
    expect(await screen.findByRole("region", { name: "Skills directory" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Projects gallery" }));
    expect(await screen.findByRole("region", { name: "Projects gallery" })).toBeInTheDocument();
  });
});

describe("staff moderation", () => {
  const staffSkills = page([{ ...ada, skills: [{ name: "Rude entry", level: 3, key: "rude entry", hidden: false }, { name: "Laser", level: 2, key: "laser", hidden: true, hide_id: 8 }] }], { facets: [] });

  it("hides a skill with a reason and restores a hidden one", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? undefined : staffSkills);
    wrap(<ShowcaseModeration makerspaceId={4} />);
    await screen.findByText("Rude entry · Can teach");
    fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: "abusive" } });
    fireEvent.click(screen.getByRole("button", { name: "Hide Rude entry" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/showcase/hides", expect.objectContaining({ method: "POST" })));
    const post = staffRequest.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toEqual({ kind: "skill", membership_id: 1, skill_key: "rude entry", reason: "abusive" });
    await waitFor(() => expect(screen.getByLabelText("Reason (optional)")).toHaveValue(""));
    fireEvent.click(screen.getByRole("button", { name: "Restore Laser" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/showcase/hides/8", { method: "DELETE" }));
  });

  it("hides a project from the projects list", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => init?.method ? undefined
      : path.includes("/projects") ? page([{ id: 3, title: "Abusive build", subtitle: "", description: "", tags: [], links: [], public_visible: true, status: "in_progress", started_on: null, finished_on: null, image_url: null, gallery: [], owner: null, teammates: [], hidden: false }])
        : staffSkills);
    wrap(<ShowcaseModeration makerspaceId={4} />);
    fireEvent.click(screen.getByRole("button", { name: "Projects", pressed: false }));
    fireEvent.click(await screen.findByRole("button", { name: "Hide Abusive build" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([, init]) => init?.method === "POST" && JSON.parse(init.body).project_id === 3)).toBe(true));
    const moderation = within(screen.getByRole("region", { name: "Skills and projects moderation" }));
    expect(moderation.getByRole("button", { name: "Projects" })).toHaveAttribute("aria-pressed", "true");
    // aud-a11y F4: a list filter is a pressed toggle, not a tab with no tab keys or panel.
    expect(moderation.queryAllByRole("tab")).toEqual([]);
  });

  it("shows a Hidden marker without a restore button when the row has no hide id", async () => {
    staffRequest.mockImplementation(async () => page([{ ...ada, skills: [{ name: "Laser", level: 2, key: "laser", hidden: true }] }], { facets: [] }));
    wrap(<ShowcaseModeration makerspaceId={4} />);
    expect(await screen.findByText("Hidden")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Restore/ })).toBeNull();
  });
});

it("sends a single trimmed project tag after typing a multi-word tag", async () => {
  memberRequest.mockResolvedValue(page([]));
  wrap(<ProjectsGallery makerspaceId={4} />);
  const input = screen.getByLabelText("Tag");
  vi.useFakeTimers();
  try {
    fireEvent.change(input, { target: { value: "Laser" } });
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    fireEvent.change(input, { target: { value: "Laser " } });
    expect(input).toHaveValue("Laser ");
    fireEvent.change(input, { target: { value: "Laser cutting " } });
    await act(async () => { await vi.advanceTimersByTimeAsync(249); });
    expect(urls().filter(url => url.includes("tag="))).toEqual([]);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(urls().filter(url => url.includes("tag="))).toEqual(["/member/makerspaces/4/projects?tag=Laser+cutting&page=1"]);
  } finally {
    vi.useRealTimers();
  }
});

it("debounces only skill suggestions while keeping the typed value", async () => {
  memberRequest.mockResolvedValue(page([], { facets: [] }));
  wrap(<SkillsDirectory makerspaceId={4} />);
  const input = screen.getByLabelText("Search skills or people");
  vi.useFakeTimers();
  try {
    fireEvent.change(input, { target: { value: "la" } });
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
    fireEvent.change(input, { target: { value: " laser " } });
    expect(input).toHaveValue(" laser ");
    await act(async () => { await vi.advanceTimersByTimeAsync(249); });
    expect(urls().filter(url => /suggestions\?q=/.test(url))).toEqual([]);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(urls().filter(url => /suggestions\?q=/.test(url))).toEqual(["/member/makerspaces/4/skills/suggestions?q=laser"]);
  } finally {
    vi.useRealTimers();
  }
});
