import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, memberRequestBlob, staffRequest, StructuredApiError, tenantPublicRequest, tenantPublicRequestBlob } from "../../../lib/api";
import { communityMemberTabs } from "../staff/CommunityMemberTabs";
import type { SpaceNotice, StaffNotice } from "./api";
import { NoticeDesk } from "./NoticeDesk";
import { PublicSpaceNotices } from "./PublicSpaceNotices";
import { SpaceNoticeBoard } from "./SpaceNoticeBoard";

vi.mock("../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(), tenantPublicRequest: vi.fn(), memberRequestBlob: vi.fn(), tenantPublicRequestBlob: vi.fn(),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const notice = (over: Partial<SpaceNotice> = {}): SpaceNotice => ({ id: 1, label: "space_notice", title: "Laser down", body: "Back Friday",
  link_url: "https://example.org/status", link_label: "Status", pinned: true, starts_at: "2026-11-18T09:00:00Z", ends_at: null,
  has_image: false, image_alt: "", ...over });
const staffNotice = (over: Partial<StaffNotice> = {}): StaffNotice => ({ ...notice(), audience: "members", status: "live", removed_at: null,
  announced_at: null, created_at: "2026-11-18T09:00:00Z", updated_at: "2026-11-18T09:00:00Z", created_by_name: "Ada", dismissed_count: 2, ...over });

beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); vi.mocked(tenantPublicRequest).mockReset(); });

describe("SpaceNoticeBoard (member)", () => {
  it("labels every notice as a space notice, opens links safely and dismisses one", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") return undefined;
      return [notice(), notice({ id: 2, title: "Cleanup day", pinned: false, link_url: "", body: "" })];
    });
    wrap(<SpaceNoticeBoard makerspaceId={3} />);
    expect(await screen.findByText("Laser down")).toBeVisible();
    expect(screen.getAllByText("Space notice")).toHaveLength(2);
    expect(screen.getByText("Pinned")).toBeVisible();
    const link = screen.getByRole("link", { name: "Status" });
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss notice: Cleanup day" }));
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalledWith("/member/makerspaces/3/space-notices/2/dismiss", expect.objectContaining({ method: "POST" })));
  });

  it("renders nothing when the board is off (404) or empty", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }));
    const { container } = wrap(<SpaceNoticeBoard makerspaceId={3} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("offers a retry when the read fails transiently", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable", detail: "Down" }));
    wrap(<SpaceNoticeBoard makerspaceId={3} />);
    expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
  });
});

describe("PublicSpaceNotices", () => {
  it("shows the public notices without a dismiss control, and nothing when there are none", async () => {
    vi.mocked(tenantPublicRequest).mockResolvedValue([notice()]);
    wrap(<PublicSpaceNotices slug="lab" />);
    expect(await screen.findByText("Laser down")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Dismiss/ })).toBeNull();
    expect(vi.mocked(tenantPublicRequest)).toHaveBeenCalledWith("lab", "/public/lab/notices/");
  });

  it("stays out of the way when the read is refused", async () => {
    vi.mocked(tenantPublicRequest).mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }));
    const { container } = wrap(<PublicSpaceNotices slug="lab" />);
    await waitFor(() => expect(vi.mocked(tenantPublicRequest)).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("offers a retry that re-reads the notices when the read fails transiently", async () => {
    vi.mocked(tenantPublicRequest).mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Down" }));
    vi.mocked(tenantPublicRequest).mockResolvedValue([notice()]);
    wrap(<PublicSpaceNotices slug="lab" />);
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Laser down")).toBeVisible();
    expect(vi.mocked(tenantPublicRequest)).toHaveBeenCalledTimes(2);
  });
});

describe("NoticeDesk (staff)", () => {
  beforeEach(() => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") return staffNotice({ id: 9 });
      if (init?.method === "PATCH") return staffNotice({ pinned: false });
      if (init?.method === "DELETE") return staffNotice({ status: "removed" });
      return { count: 2, results: [staffNotice(), staffNotice({ id: 5, title: "Old news", status: "removed", pinned: false })] };
    });
  });

  it("lists history with status, who posted and how many dismissed; removed rows have no actions", async () => {
    wrap(<NoticeDesk makerspaceId={3} />);
    expect(await screen.findByText("Old news")).toBeVisible();
    expect(screen.getByText("Removed")).toBeVisible();
    expect(screen.getAllByText(/Posted by Ada · dismissed by 2/)).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /Remove notice/ })).toHaveLength(1);
  });

  it("posts a notice with the chosen audience, pin and dates", async () => {
    wrap(<NoticeDesk makerspaceId={3} />);
    await screen.findByText("Old news");
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Open late Friday" } });
    fireEvent.change(screen.getByLabelText("Who sees it"), { target: { value: "public" } });
    fireEvent.click(screen.getByLabelText("Pin to the top and tell members"));
    fireEvent.click(screen.getByRole("button", { name: "Post notice" }));
    await waitFor(() => {
      const call = vi.mocked(staffRequest).mock.calls.find(([, init]) => init?.method === "POST");
      expect(call?.[0]).toBe("/admin/makerspaces/3/space-notices");
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({ title: "Open late Friday", audience: "public", pinned: true, ends_at: null });
    });
  });

  it("edits through PATCH and removes through DELETE", async () => {
    wrap(<NoticeDesk makerspaceId={3} />);
    await screen.findByText("Old news");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    // screens-07 F4: the form opens over the row, and the empty "post" form stays where it was.
    const dialog = within(screen.getByRole("dialog", { name: "Edit notice" }));
    expect(dialog.getByRole("form", { name: "Edit notice" })).toBeVisible();
    fireEvent.change(dialog.getByLabelText("Title"), { target: { value: "Laser back" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/space-notices/1", expect.objectContaining({ method: "PATCH" })));
    fireEvent.click(await screen.findByRole("button", { name: "Remove notice: Laser down" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Laser down" })).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/space-notices/1", expect.objectContaining({ method: "DELETE" })));
  });

  it("shows the server's refusal in an alert", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new StructuredApiError(400, { code: "invalid", detail: "The notice must end after it starts." });
      return { count: 0, results: [] };
    });
    wrap(<NoticeDesk makerspaceId={3} />);
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Post notice" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The notice must end after it starts.");
  });
});

describe("Members tabs", () => {
  it("add the notice board, pauses and lost and found only while each capability and the module are on", () => {
    expect(communityMemberTabs(["notifications.notice_board"], true).map((tab) => tab.key)).toEqual(["notices"]);
    expect(communityMemberTabs(["membership.freeze", "membership.lost_found"], true).map((tab) => tab.key)).toEqual(["pauses", "lostfound"]);
    expect(communityMemberTabs(["membership.freeze"], false)).toEqual([]);
  });
});

describe("notice pictures", () => {
  beforeEach(() => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:notice"), revokeObjectURL: vi.fn() }));
    vi.mocked(memberRequestBlob).mockReset().mockResolvedValue(new Blob(["x"], { type: "image/webp" }));
    vi.mocked(tenantPublicRequestBlob).mockReset().mockResolvedValue(new Blob(["x"], { type: "image/webp" }));
  });

  it("fetches a member's picture through the member route", async () => {
    vi.mocked(memberRequest).mockResolvedValue([notice({ has_image: true, image_alt: "The laser" })]);
    wrap(<SpaceNoticeBoard makerspaceId={3} />);
    expect(await screen.findByRole("img", { name: "The laser" })).toHaveAttribute("src", "blob:notice");
    expect(vi.mocked(memberRequestBlob)).toHaveBeenCalledWith("/member/makerspaces/3/space-notices/1/image");
    expect(vi.mocked(tenantPublicRequestBlob)).not.toHaveBeenCalled();
  });

  it("fetches a public picture through the public route only", async () => {
    vi.mocked(tenantPublicRequest).mockResolvedValue([notice({ has_image: true, image_alt: "The laser" })]);
    wrap(<PublicSpaceNotices slug="lab" />);
    expect(await screen.findByRole("img", { name: "The laser" })).toBeVisible();
    expect(vi.mocked(tenantPublicRequestBlob)).toHaveBeenCalledWith("lab", "/public/lab/notices/1/image/");
    expect(vi.mocked(memberRequestBlob)).not.toHaveBeenCalled();
  });

  it("shows a text fallback when the picture is refused", async () => {
    vi.mocked(memberRequest).mockResolvedValue([notice({ has_image: true, image_alt: "The laser" })]);
    vi.mocked(memberRequestBlob).mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "gone" }));
    wrap(<SpaceNoticeBoard makerspaceId={3} />);
    expect(await screen.findByText("Picture unavailable: The laser")).toBeVisible();
  });

  it("lets staff upload (multipart) and remove a picture", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST" || init?.method === "DELETE") return staffNotice();
      return { count: 1, results: [staffNotice()] };
    });
    wrap(<NoticeDesk makerspaceId={3} />);
    const input = await screen.findByLabelText(/Add a picture/);
    const file = new File(["png"], "photo.png", { type: "image/png" });
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText("Picture description"), { target: { value: "The laser" } });
    fireEvent.click(screen.getByRole("button", { name: "Upload picture" }));
    await waitFor(() => {
      const call = vi.mocked(staffRequest).mock.calls.find(([path]) => path === "/admin/makerspaces/3/space-notices/1/image");
      expect(call?.[1]?.method).toBe("POST");
      const body = call?.[1]?.body as FormData;
      expect(body.get("alt_text")).toBe("The laser");
      expect((body.get("file") as File).name).toBe("photo.png");
    });
  });

  it("shows the refusal when the picture cannot be attached", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new StructuredApiError(403, { code: "permission_denied", detail: "Page editing requires an authorized owner account." });
      return { count: 1, results: [staffNotice()] };
    });
    wrap(<NoticeDesk makerspaceId={3} />);
    fireEvent.change(await screen.findByLabelText(/Add a picture/), { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
    fireEvent.change(screen.getByLabelText("Picture description"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Upload picture" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Page editing requires an authorized owner account.");
  });
});
