import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { ShowcaseTabs } from "./ShowcaseTabs";
import { useProjectMutation } from "./api";
import mediaSource from "./ProjectMedia.tsx?raw";

vi.mock("./ProjectsGallery", () => ({ ProjectsGallery: () => <div>Projects panel</div> }));
vi.mock("./SkillsDirectory", () => ({ SkillsDirectory: () => <div>Skills panel</div> }));

it("links the active tab and panel with accessible names", () => {
  render(<ShowcaseTabs makerspaceId={7} />);
  fireEvent.click(screen.getByRole("tab", { name: "Projects gallery" }));
  const panel = screen.getByRole("tabpanel", { name: "Projects gallery" });
  expect(panel).toHaveTextContent("Projects panel");
  expect(screen.getByRole("tab", { name: "Projects gallery" })).toHaveAttribute("aria-controls", panel.id);
});

it("marks the member showcase cache stale after a project mutation", async () => {
  const client = new QueryClient();
  const gallery = ["member", "showcase", 7, "projects"];
  client.setQueryData(gallery, []);
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useProjectMutation(async (_id: number) => ({})), { wrapper });
  await act(async () => { await result.current.mutateAsync(9); });
  expect(client.getQueryState(gallery)?.isInvalidated).toBe(true);
});

it("limits both of the media pickers to the supported image types", () => {
  expect(mediaSource.match(/accept="image\/jpeg,image\/png,image\/webp"/g)).toHaveLength(2);
});
