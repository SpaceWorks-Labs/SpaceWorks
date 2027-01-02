import { useLayoutEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { staffRequestBlob, tenantPublicRequestBlob } from "../../lib/api";
import { NoticeImage } from "../community/notices/NoticeImage";
import { PrivateWebsiteImage } from "../staff/PrivateWebsiteImage";
import { PageImage } from "./PageImage";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), staffRequestBlob: vi.fn(), tenantPublicRequestBlob: vi.fn(),
}));

const oldAsset = new Blob(["old bytes"]);
const newAsset = new Blob(["new bytes"]);
const createUrl = vi.fn((blob: Blob) => blob === oldAsset ? "blob:old" : "blob:new");
const revokeUrl = vi.fn();
beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = createUrl;
    static revokeObjectURL = revokeUrl;
  });
});
afterEach(() => vi.unstubAllGlobals());

const testClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

it("hides the old published image immediately when the publication token changes", async () => {
  let finish!: (blob: Blob) => void;
  vi.mocked(tenantPublicRequestBlob).mockResolvedValueOnce(oldAsset)
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const client = testClient();
  const frame = (token: string) => <QueryClientProvider client={client}>
    <PageImage url="/api/v1/public/alpha/assets/1/" alt="Event poster" slug="alpha" token={token} />
  </QueryClientProvider>;
  const { rerender, unmount } = render(frame("first"));
  expect(await screen.findByRole("img", { name: "Event poster" })).toHaveAttribute("src", "blob:old");
  rerender(frame("second"));
  expect(screen.queryByRole("img", { name: "Event poster" })).toBeNull();
  expect(revokeUrl).toHaveBeenCalledExactlyOnceWith("blob:old");
  finish(newAsset);
  expect(await screen.findByRole("img", { name: "Event poster" })).toHaveAttribute("src", "blob:new");
  unmount();
  expect(revokeUrl.mock.calls).toEqual([["blob:old"], ["blob:new"]]);
});

it("hides the earlier notice while bytes for another notice load", async () => {
  let finish!: (blob: Blob) => void;
  const load = vi.fn<() => Promise<Blob>>().mockResolvedValueOnce(oldAsset)
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const client = testClient();
  const frame = (noticeId: number) => <QueryClientProvider client={client}>
    <NoticeImage queryKey={["member-notice", 7, noticeId]} alt={`Notice ${noticeId}`} load={load} />
  </QueryClientProvider>;
  const { rerender } = render(frame(1));
  expect(await screen.findByRole("img", { name: "Notice 1" })).toHaveAttribute("src", "blob:old");
  rerender(frame(2));
  expect(screen.queryByRole("img", { name: "Notice 2" })).toBeNull();
  expect(revokeUrl).toHaveBeenCalledExactlyOnceWith("blob:old");
  finish(newAsset);
  expect(await screen.findByRole("img", { name: "Notice 2" })).toHaveAttribute("src", "blob:new");
});

it("never commits the prior image under a cached private preview's new label", async () => {
  const client = testClient();
  vi.mocked(staffRequestBlob).mockImplementation(async url => url.endsWith("/1/") ? oldAsset : newAsset);
  const first = "/api/v1/admin/spaces/2/website/assets/1/";
  const second = "/api/v1/admin/spaces/2/website/assets/2/";
  const committed = vi.fn();
  function Frame({ url }: { url: string }) {
    useLayoutEffect(() => {
      if (url === second) committed(document.querySelector("img[alt=Preview]")?.getAttribute("src"));
    }, [url]);
    return <PrivateWebsiteImage url={url} alt="Preview" />;
  }
  const frame = (url: string) => <QueryClientProvider client={client}><Frame url={url} /></QueryClientProvider>;
  const { rerender } = render(frame(first));
  expect(await screen.findByRole("img", { name: "Preview" })).toHaveAttribute("src", "blob:old");
  client.setQueryData(["website-private-image", second], newAsset);
  rerender(frame(second));
  expect(committed).toHaveBeenCalledExactlyOnceWith(undefined);
  expect(await screen.findByRole("img", { name: "Preview" })).toHaveAttribute("src", "blob:new");
});
