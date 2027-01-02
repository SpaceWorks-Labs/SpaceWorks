// line-web-02 round 2, P4-F2..F5 and F15: the hackathon submission upload editor, asset list and original video.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { AssetList } from "../../features/events/hackathonSubmissions/AssetList";
import { OriginalVideo } from "../../features/events/hackathonSubmissions/OriginalVideo";
import { UploadEditor } from "../../features/events/hackathonSubmissions/UploadEditor";

const mocks = vi.hoisted(() => ({ upload: vi.fn(), request: vi.fn(), blobWithHeaders: vi.fn(), blob: vi.fn() }));
vi.mock("../../features/events/hackathonSubmissions/upload", () => ({
  ProjectUploadError: class ProjectUploadError extends Error {}, uploadProjectFile: mocks.upload }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.request,
  memberRequestBlobWithHeaders: mocks.blobWithHeaders, memberRequestBlob: mocks.blob }));

const scope = { accountId: 1, makerspaceId: 2, eventId: 3, teamId: 4 };
const options = [{ group: "fab-3dprint", label: "3D print", extensions: ["stl"] }];
const advance = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };

beforeEach(() => { vi.clearAllMocks(); vi.useFakeTimers({ shouldAdvanceTime: true }); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

function editor(onUploaded = vi.fn()) {
  render(<UploadEditor scope={scope} allowedOrigins={[]} options={options} onUploaded={onUploaded} />);
  const input = screen.getByLabelText("Project file") as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["x"], "part.stl")] } });
  return input;
}
const startUpload = () => fireEvent.click(screen.getByRole("button", { name: "Upload file" }));

describe("P4-F2 upload errors", () => {
  it("P4-F2 shows Pause as a status, not an error", async () => {
    mocks.upload.mockImplementation(({ signal }: { signal: AbortSignal }) => new Promise((_, reject) =>
      signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))));
    editor();
    startUpload();
    fireEvent.click(await screen.findByRole("button", { name: "Pause upload" }));
    expect(await screen.findByText("Upload paused. Select the same file to resume.")).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/aborted/i)).toBeNull();
  });
  it("P4-F2 hides a raw browser error behind the translated retry message", async () => {
    mocks.upload.mockRejectedValue(new TypeError("Failed to fetch"));
    editor();
    startUpload();
    expect(await screen.findByText("Upload interrupted. Select the same file to resume.")).toBeVisible();
    expect(screen.queryByText("Failed to fetch")).toBeNull();
  });
});

it("P4-F15 clears the file input on success and shows a native progress element while uploading", async () => {
  let finish: (asset: unknown) => void = () => undefined;
  mocks.upload.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const onUploaded = vi.fn();
  const input = editor(onUploaded);
  const cleared = vi.fn();
  Object.defineProperty(input, "value", { configurable: true, get: () => "C:\\fakepath\\part.stl", set: cleared });
  startUpload();
  const bar = await screen.findByRole("progressbar", { name: "Upload progress" });
  expect(bar.tagName).toBe("PROGRESS");
  expect(screen.queryByText(/Uploaded \d+%/)).toBeNull();
  await act(async () => { finish({ asset_id: 9 }); });
  await waitFor(() => expect(onUploaded).toHaveBeenCalled());
  expect(cleared).toHaveBeenCalledWith("");
});

describe("P4-F3 and P4-F4 asset list", () => {
  const show = () => render(<QueryClientProvider client={new QueryClient()}>
    <AssetList scope={scope} assetIds={[9]} publicIds={[]} disabled={false} onConsent={vi.fn()} onRemove={vi.fn()} />
  </QueryClientProvider>);
  const statusReads = () => mocks.request.mock.calls.length;

  it("P4-F3 stops polling a permanently failed status read and offers a manual refresh", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(404, {}));
    show();
    await screen.findByText("Status unavailable");
    expect(statusReads()).toBe(1);
    await advance(7000);
    expect(statusReads()).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Refresh file status" }));
    await waitFor(() => expect(statusReads()).toBe(2));
  });
  it("P4-F3 keeps polling while the file is still being checked", async () => {
    mocks.request.mockResolvedValue({ asset_id: 9, filename: "a.stl", extension: "stl", state: "validating", bytes: 1 });
    show();
    await screen.findByText("Checking file");
    await advance(4500);
    expect(statusReads()).toBeGreaterThan(1);
  });
  it("P4-F4 shows an alert beside the file when its download fails", async () => {
    mocks.request.mockResolvedValue({ asset_id: 9, filename: "a.stl", extension: "stl", state: "ready", kind: "fab-3dprint", bytes: 1 });
    mocks.blobWithHeaders.mockRejectedValue(new StructuredApiError(500, {}));
    mocks.blob.mockReturnValue(new Promise(() => undefined));
    show();
    const download = await screen.findByRole("button", { name: "Download a.stl" });
    await waitFor(() => expect(download).toBeEnabled());
    fireEvent.click(download);
    expect(await screen.findByRole("alert")).toHaveTextContent("The file could not be downloaded.");
    expect(screen.getByRole("button", { name: "Download a.stl" })).toBeVisible();
  });
});

it("P4-F5 revokes the blob URL and restores the load button when the video cannot be decoded", async () => {
  const create = vi.fn().mockReturnValue("blob:video-1"), revoke = vi.fn();
  const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  URL.createObjectURL = create; URL.revokeObjectURL = revoke;
  onTestFinished(() => { URL.createObjectURL = original.create; URL.revokeObjectURL = original.revoke; });
  const load = vi.fn().mockResolvedValue(new Blob(["abc"]));
  const { container } = render(<OriginalVideo bytes={3} playable load={load} download={() => undefined} />);
  fireEvent.click(screen.getByRole("button", { name: "Load original video" }));
  await waitFor(() => expect(container.querySelector("video")).not.toBeNull());
  expect(revoke).not.toHaveBeenCalled();
  fireEvent.error(container.querySelector("video")!);
  await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:video-1"));
  expect(container.querySelector("video")).toBeNull();
  expect(screen.getByRole("button", { name: "Load original video" })).toBeVisible();
  expect(screen.getByText("The original video could not be loaded. You can retry or download it.")).toBeVisible();
});
