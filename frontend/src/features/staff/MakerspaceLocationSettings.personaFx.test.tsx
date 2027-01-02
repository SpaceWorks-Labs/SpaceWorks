// persona-fx-public F7: staff can write the accessibility notes the public home and event venue show.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { MakerspaceLocationSettings } from "./MakerspaceLocationSettings";
import type { Makerspace } from "./StaffPanels";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

it("sends the accessibility notes with the location and limits them to 1000 characters", async () => {
  const space = { id: 3, name: "Lab", slug: "lab", location: "Main St", map_url: "", accessibility_notes: "" } as unknown as Makerspace;
  staffRequest.mockImplementation(async (_path: string, init: RequestInit) => ({ ...space, ...JSON.parse(String(init.body)) }));
  const view = render(<QueryClientProvider client={new QueryClient()}><MakerspaceLocationSettings makerspace={space} loading={false} /></QueryClientProvider>);
  const notes = screen.getByLabelText(/^Accessibility notes \(optional\)/);
  expect(notes).toHaveAttribute("maxLength", "1000");
  fireEvent.change(notes, { target: { value: " Step-free side door. " } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(1));
  const [path, init] = staffRequest.mock.calls[0];
  expect(path).toBe("/admin/makerspaces/3");
  expect(JSON.parse(String(init.body))).toMatchObject({ accessibility_notes: "Step-free side door.", location: "Main St" });
});
