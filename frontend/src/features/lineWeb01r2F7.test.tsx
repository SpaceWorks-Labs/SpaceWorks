// line-web-01-r2 F7: regression tests for round-1 fixes in feature pages. Each `it` names the finding it guards and
// fails if that fix is reverted.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { NotFoundPage } from "./NotFoundPage";
import { DelightProvider } from "../components/delight/DelightProvider";
import { ResumeVault } from "./accountSavedDetails/ResumeVault";
import { completeResume, createResume, deleteResume, resumeStatus, uploadResume } from "./accountSavedDetails/api";
import type { ResumeAsset } from "./accountSavedDetails/types";

vi.mock("./accountSavedDetails/api", () => ({ completeResume: vi.fn(), createResume: vi.fn(), deleteResume: vi.fn(), downloadResume: vi.fn(),
  resumeStatus: vi.fn(), saveBlob: vi.fn(), saveDetail: vi.fn(), uploadResume: vi.fn() }));
vi.mock("../lib/api/sessionTokens", () => ({ getSessionGeneration: () => 1 }));

it("P6-F7 lets the same PDF be picked a second time", async () => {
  const asset: ResumeAsset = { asset_id: 41, state: "uploading", sha256: "", bytes: 20, version: 1, generation: 1,
    upload: { method: "POST", url: "https://storage.example/upload", fields: {}, expires_at: "2099-01-01T00:00:00Z" } };
  vi.mocked(createResume).mockResolvedValue(asset);
  vi.mocked(uploadResume).mockResolvedValue(undefined);
  vi.mocked(completeResume).mockResolvedValue({ ...asset, state: "validating", version: 2 });
  vi.mocked(resumeStatus).mockResolvedValue({ ...asset, state: "ready", version: 3, sha256: "abc" });
  vi.mocked(deleteResume).mockResolvedValue({ ...asset, state: "deleting", version: 4 });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <ResumeVault actorId={1} /></QueryClientProvider>);
  // A browser fires no `change` when the picked file equals the input's current value; only clearing it re-arms the picker.
  const input = screen.getByLabelText("Private résumé") as HTMLInputElement;
  let shown = "";
  Object.defineProperty(input, "value", { configurable: true, get: () => shown, set: (next: string) => { shown = next; } });
  const pick = (file: File) => {
    const next = `C:\\fakepath\\${file.name}`;
    if (next === shown) return;
    shown = next;
    fireEvent.change(input, { target: { files: [file] } });
  };
  // The finding's path: upload, delete, then choose the same file again.
  const pdf = new File(["pdf bytes"], "resume.pdf", { type: "application/pdf" });
  pick(pdf);
  fireEvent.click(screen.getByRole("button", { name: "Upload PDF" }));
  fireEvent.click(await screen.findByRole("button", { name: "Delete uploaded résumé…" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(deleteResume).toHaveBeenCalledOnce());
  await waitFor(() => expect(screen.getByRole("button", { name: "Upload PDF" })).toBeDisabled());
  pick(pdf);
  expect(screen.getByRole("button", { name: "Upload PDF" })).toBeEnabled();
});

it("P6-F8 keeps an already-encoded slug as it is in Back to home", () => {
  render(<MemoryRouter initialEntries={["/m/caf%C3%A9/missing-tool"]}><DelightProvider enabled={false}><NotFoundPage /></DelightProvider></MemoryRouter>);
  expect(screen.getByRole("link", { name: "Back to home" })).toHaveAttribute("href", "/m/caf%C3%A9");
});
