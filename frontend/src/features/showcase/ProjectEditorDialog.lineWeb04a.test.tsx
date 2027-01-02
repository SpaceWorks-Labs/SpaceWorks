/** line-web-04a P3-F5 (upload labels show keyboard focus) and P3-F8 (disabled Create says why; reachable by keyboard in r2 F6). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ProjectEditorDialog } from "./ProjectEditorDialog";
import { ProjectMedia } from "./ProjectMedia";
import type { ShowcaseProject } from "./types";

const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

it("gives the banner and gallery upload controls a visible keyboard focus ring", () => {
  const project = { id: 3, title: "Robot", image_url: null, gallery: [] } as unknown as ShowcaseProject & { id: number };
  wrap(<ProjectMedia project={project} />);
  for (const name of ["Upload banner", "Add gallery image"]) {
    const label = screen.getByText(name).closest("label")!;
    expect(label.className).toContain("has-[:focus-visible]:outline-2");
    expect(label.className).toContain("has-[:focus-visible]:outline-focus");
  }
});

it("explains why Create project is disabled", async () => {
  api.memberRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
  wrap(<ProjectEditorDialog project={null} selfId={1} onClose={() => undefined} />);
  const create = await screen.findByRole("button", { name: "Create project" });
  expect(create).toHaveAttribute("aria-disabled", "true");
  // Reachable by keyboard, so the reason is announced on Tab (line-web-04a-r2 F6).
  create.focus();
  expect(create).toHaveFocus();
  expect(create).toHaveAccessibleDescription("Add a project title to save.");
  fireEvent.click(create);
  expect(api.memberRequest.mock.calls.some(([, init]) => (init as RequestInit | undefined)?.method === "POST")).toBe(false);
  fireEvent.change(screen.getByLabelText("Project title"), { target: { value: "Robot" } });
  expect(create).not.toHaveAttribute("aria-disabled");
});

it("refuses an eleventh tag instead of dropping it, and stops saying saved after an edit (screens-07 F22)", async () => {
  api.memberRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { id: 9, title: "Robot", tags: [], links: [], gallery: [], is_owner: true, status: "in_progress" } : { count: 0, next: null, previous: null, results: [] });
  wrap(<ProjectEditorDialog project={null} selfId={1} onClose={() => undefined} />);
  fireEvent.change(await screen.findByLabelText("Project title"), { target: { value: "Robot" } });
  const tags = screen.getByLabelText(/Project tags/);
  fireEvent.change(tags, { target: { value: Array.from({ length: 11 }, (_, n) => `t${n}`).join(", ") } });
  expect(screen.getByRole("button", { name: "Create project" })).toHaveAttribute("aria-disabled", "true");
  expect(tags).toHaveAccessibleDescription(/Use up to 10 tags\./);
  fireEvent.change(tags, { target: { value: "one, two" } });
  fireEvent.click(screen.getByRole("button", { name: "Create project" }));
  expect(await screen.findByText("Project saved.")).toBeInTheDocument();
  fireEvent.change(tags, { target: { value: "one, two, three" } });
  expect(screen.queryByText("Project saved.")).toBeNull();
});
