// line-web-02 round 2, P5-F13: the event résumé panel clears the native picker and says when a download fails.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { EventResumePanel } from "../../features/events/programme/EventResumePanel";

const mocks = vi.hoisted(() => ({ member: vi.fn(), blob: vi.fn(), presigned: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.member, memberRequestBlob: mocks.blob }));
vi.mock("../../features/events/programme/uploadPolicy", () => ({ uploadToPresigned: mocks.presigned }));
vi.mock("../../features/events/hackathonGallery/ResumeSharing", () => ({ ResumeSharing: () => null }));

const row = { asset_id: 5, filename: "cv.pdf", state: "ready", version: 1, generation: 1, allowed_actions: ["delete"] };
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventResumePanel scope={{ accountId: 1, makerspaceId: 2, eventId: 3 }} /></QueryClientProvider>);

beforeEach(() => {
  mocks.member.mockReset(); mocks.blob.mockReset(); mocks.presigned.mockReset().mockResolvedValue({ ok: true });
  mocks.member.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && path.endsWith("/participant-resumes/")) return { asset_id: 5, version: 1, generation: 1,
      upload: { method: "POST", url: "https://storage.example/up", fields: { key: "k" } } };
    if (init?.method === "POST") return {};
    return { count: 1, next: null, previous: null, results: [row] };
  });
});

it("P5-F13 shows an alert beside the file when the download fails", async () => {
  mocks.blob.mockRejectedValue(new StructuredApiError(500, {}));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Download my résumé" }));
  expect(await screen.findByText("The résumé could not be downloaded.")).toBeVisible();
});

it("P5-F13 clears the native file picker after a successful upload", async () => {
  show();
  await screen.findByRole("button", { name: "Download my résumé" });
  const input = screen.getByLabelText(/PDF résumé/) as HTMLInputElement;
  const cleared = vi.fn();
  Object.defineProperty(input, "value", { configurable: true, get: () => "C:\\fakepath\\cv.pdf", set: cleared });
  fireEvent.change(input, { target: { files: [new File(["%PDF"], "cv.pdf", { type: "application/pdf" })] } });
  fireEvent.click(screen.getByRole("button", { name: "Upload event résumé" }));
  await waitFor(() => expect(cleared).toHaveBeenCalledWith(""));
});
