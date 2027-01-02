import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { memberRequest, memberRequestBlob, memberRequestBlobWithHeaders } from "../../../lib/api";
import { AssetList } from "./AssetList";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), memberRequest: vi.fn(), memberRequestBlob: vi.fn(), memberRequestBlobWithHeaders: vi.fn() }));

const scope = { accountId: 1, makerspaceId: 2, eventId: 3, teamId: 4 };
const file = { asset_id: 9, filename: "workshop.stl", extension: "stl", kind: "fab-3dprint", bytes: 1 };
const show = (report = vi.fn()) => render(<QueryClientProvider client={new QueryClient()}>
  <AssetList scope={scope} assetIds={[9]} publicIds={[]} disabled={false}
    onConsent={vi.fn()} onRemove={vi.fn()} onReadinessChange={report} />
</QueryClientProvider>);
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("reports a rejected file by name so the editor can tell the member what to remove", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ ...file, state: "rejected" });
  const report = vi.fn();
  show(report);
  expect(await screen.findByText("Rejected")).toBeVisible();
  expect(screen.getByRole("button", { name: "Remove workshop.stl from draft" })).toBeVisible();
  await waitFor(() => expect(report).toHaveBeenLastCalledWith(false,
    "Remove workshop.stl: this file did not pass the file check."));
});

it.each([
  ["attachment; filename=download; filename*=UTF-8''chassis%20v2.stl", "chassis v2.stl"],
  ['attachment; filename="chassis; v2.stl"; filename*=UTF-8\'\'%ZZ', "chassis; v2.stl"],
  ["", "project-file-9.stl"],
])("saves the project file as %s using the response header or its extension", async (disposition, filename) => {
  vi.mocked(memberRequest).mockResolvedValue({ ...file, state: "ready" });
  vi.mocked(memberRequestBlobWithHeaders).mockResolvedValue({
    blob: new Blob(["x"]), headers: new Headers({ "Content-Disposition": disposition }),
  });
  let signal: AbortSignal | null | undefined;
  vi.mocked(memberRequestBlob).mockImplementation((path, options) => {
    if (!path.endsWith("preview/")) return Promise.resolve(new Blob(["x"]));
    signal = options?.signal;
    return new Promise(() => {});
  });
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:file";
    static revokeObjectURL = revoke;
  });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Download workshop.stl" }));
  await waitFor(() => expect(names).toEqual([filename]));
  expect(memberRequestBlobWithHeaders).toHaveBeenCalledWith("/member/makerspaces/2/events/3/assets/9/download/");
  expect(revoke).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Load preview" }));
  fireEvent.click(await screen.findByRole("button", { name: "Cancel preview" }));
  expect(signal?.aborted).toBe(true);
});
