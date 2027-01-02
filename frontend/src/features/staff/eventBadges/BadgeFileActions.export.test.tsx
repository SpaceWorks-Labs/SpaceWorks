import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()),
  staffRequest: request }));

import type { CardDesign } from "../../../components/card-designer/cardTypes";
import { BadgeFileActions } from "./BadgeFileActions";
import { defaultSettings } from "./badgeNormalize";

// Decision 930: "Export design" goes through the server's audited badge-export route (which writes
// `card_design.exported`), after saving any unsaved edit, instead of building the file in the browser.
const settings = defaultSettings("Build Night", "Tinkerspace");
const design = { id: 41, revision: 2 } as unknown as CardDesign;
const serverFile = { kind: "spaceworks-event-badge", version: 1, settings };

function mount({ canEdit = true, isSaved = (): boolean => true, flush = vi.fn(async () => undefined) } = {}) {
  const onNotice = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><BadgeFileActions eventId={7} design={design} settings={settings} longNames={false}
    canEdit={canEdit} flush={flush} isSaved={isSaved} adopt={vi.fn()} onNotice={onNotice} onConverted={vi.fn()} /></QueryClientProvider>);
  return { onNotice, flush };
}

let created: Blob | undefined;
beforeEach(() => {
  request.mockReset();
  created = undefined;
  URL.createObjectURL = vi.fn((blob: Blob) => { created = blob; return "blob:badge"; });
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});

it("saves pending edits, then downloads the file the audited server route returns", async () => {
  request.mockResolvedValue(serverFile);
  const { flush } = mount();
  fireEvent.click(screen.getByRole("button", { name: "Export design" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/card-designs/41/badge-export"));
  expect(flush).toHaveBeenCalledTimes(1);
  expect(flush.mock.invocationCallOrder[0]).toBeLessThan(request.mock.invocationCallOrder[0]);
  await waitFor(() => expect(created).toBeDefined());
  expect(JSON.parse(await created!.text())).toEqual(serverFile);
});

it("refuses to export an older server copy when the unsaved edit did not save", async () => {
  const { onNotice } = mount({ isSaved: () => false });
  fireEvent.click(screen.getByRole("button", { name: "Export design" }));
  await waitFor(() => expect(onNotice).toHaveBeenCalledWith(expect.objectContaining({ tone: "danger",
    text: expect.stringContaining("aren't saved yet") })));
  expect(request).not.toHaveBeenCalled();
  expect(created).toBeUndefined();
});

it("shows a server refusal and offers no export to someone who cannot edit the design", async () => {
  request.mockRejectedValue(new Error("You cannot edit this card design."));
  const { onNotice } = mount();
  fireEvent.click(screen.getByRole("button", { name: "Export design" }));
  await waitFor(() => expect(onNotice).toHaveBeenCalledWith({ tone: "danger", text: "You cannot edit this card design." }));
  cleanup();
  mount({ canEdit: false });
  expect(screen.queryByRole("button", { name: "Export design" })).toBeNull();
});
