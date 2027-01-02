import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { Calendar } from "lucide-react";
import { ActionControl } from "./ActionControl";
import { Avatar } from "./Avatar";
import { BulkActionToolbar } from "./BulkActionToolbar";
import { CameraTorch } from "./CameraTorch";
import { DataTable } from "./DataTable";
import { FormErrorSummary } from "./FormErrorSummary";
import { GalleryEditor } from "./GalleryEditor";
import { ThemeToggle } from "../ThemeToggle";
import { JobTray } from "./JobTray";
import { ListRow } from "./ListRow";
import { Metric } from "./Metric";
import { PagePager } from "./PagePager";
import { SearchField } from "./SearchField";
import { SegmentedControl } from "./SegmentedControl";
import { formatRelativeTime } from "./RelativeTime";
import { statusStageLabel } from "./StatusStepper";
import { clearJobs, trackJob } from "./jobStore";
import { StructuredApiError } from "../../lib/api/errors";
import { PhotoCropDialog } from "../photo-crop/PhotoCropDialog";
import { DelightArt } from "../delight/Artwork";
import { DelightProvider, eggsAllowed } from "../delight/DelightProvider";
import { PassState } from "../delight/PassState";
import { chooseTheme } from "../../lib/theme";
import { SidebarSection } from "../shell/SidebarSection";
import { FilterPopover } from "../layouts/FilterPopover";
import { FormPageLayout } from "../layouts/FormPageLayout";
import { PublicDetailLayout } from "../layouts/PublicDetailLayout";
import { FlowLayout } from "../layouts/FlowLayout";
import { PublicLayout } from "../layouts/PublicLayout";
import { SuccessCard } from "../delight/SuccessCard";
import { PositionedLayoutEditor } from "../print-layout/PositionedLayoutEditor";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
afterEach(() => { clearJobs(); request.mockReset(); vi.useRealTimers(); });

it("places the public skip link before the navigation", () => {
  const view = render(<PublicLayout makerspace={{ name: "Demo", slug: "demo" }} nav={[{ label: "Tools", href: "/tools" }]}
    header={{ title: "Inventory" }} footer={{ links: [] }} state={{ status: "ready" }}><p>Content</p></PublicLayout>);
  const skip = screen.getByRole("link", { name: "Skip to main content" });
  expect(view.container.querySelector("a")).toBe(skip);
  expect(screen.getAllByRole("link", { name: "Skip to main content" })).toHaveLength(1);
  expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
});

it("preserves a result's live region across result changes", () => {
  const view = render(<SuccessCard kind="success" name="Checked in" message="First outcome" resultId="first" />);
  const region = screen.getByRole("status");
  view.rerender(<SuccessCard kind="already" name="Checked in" message="Second outcome" resultId="second" />);
  expect(screen.getByRole("status")).toBe(region);
  expect(region).toHaveTextContent("Second outcome");
});

it("blocks double submit while keeping a real submit button", async () => {
  const submit = vi.fn();
  render(<FormPageLayout state={{ status: "ready" }} header={{ title: "Edit" }}
    form={<><input name="first" /><input name="second" /></>} submit={{ label: "Save", onClick: submit }} />);
  const button = screen.getByRole("button", { name: "Save" });
  expect(button).toHaveAttribute("type", "submit");
  await act(async () => {
    fireEvent.submit(button.closest("form")!);
    fireEvent.submit(button.closest("form")!);
  });
  expect(submit).toHaveBeenCalledTimes(1);
});

it("allows keyboard edits with intermediate geometry and font values", () => {
  const change = vi.fn();
  render(<PositionedLayoutEditor widthMm={85} heightMm={54} gridMm={5} onChange={change}
    elements={[{ field: "name", x_mm: 0, y_mm: 0, width_mm: 40, height_mm: 10, font_size_pt: 10, font: "sans", align: "left", colour: "#000000", bold: false }]} />);
  const font = screen.getByRole("spinbutton", { name: /Font size/ });
  fireEvent.change(font, { target: { value: "1" } });
  expect(font).toHaveValue(1);
  fireEvent.change(font, { target: { value: "12" } });
  fireEvent.blur(font);
  expect(change).toHaveBeenCalledExactlyOnceWith([expect.objectContaining({ font_size_pt: 12 })]);
});

it("shows a visible reason and safely blocks a focusable disabled action", () => {
  const run = vi.fn();
  render(<ActionControl action={{ label: "Remove", disabled: true, disabledReason: "A record still uses it.", onClick: run }} />);
  const control = screen.getByRole("button", { name: "Remove" });
  expect(screen.getByText("A record still uses it.")).toBeVisible();
  expect(control).toHaveAccessibleDescription("A record still uses it.");
  control.focus();
  expect(control).toHaveFocus();
  fireEvent.click(control);
  expect(run).not.toHaveBeenCalled();
});

it("stops polling a job whose status endpoint permanently refused the request", async () => {
  vi.useFakeTimers();
  const missing = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  expect(missing).toMatchObject({ status: 404, code: "not_found" });
  request.mockRejectedValue(missing);
  trackJob({ key: "job", label: "Job", makerspaceId: 1, endpoint: "/report/job", status: "running" });
  render(<QueryClientProvider client={new QueryClient()}><JobTray makerspaceId={1} /></QueryClientProvider>);
  await act(async () => vi.advanceTimersByTimeAsync(30_000));
  expect(request).toHaveBeenCalledTimes(1);
});

it("names a selectable row for the person in it", () => {
  render(<DataTable columns={[{ key: "name", header: "Name" }]} data={[{ id: 5, name: "Asha Rao" }]}
    selectedIds={[]} onSelectionChange={vi.fn()} getRowLabel={row => row.name} />);
  expect(screen.getByRole("checkbox", { name: "Select Asha Rao" })).toBeInTheDocument();
});

it("lets a user collapse the open More group containing the active page", () => {
  const item = (key: string) => ({ key, label: key, href: "/" + key, icon: Calendar });
  // Sidebar links navigate through the router (view transitions), so the section renders inside one.
  render(<MemoryRouter><SidebarSection owner="" activeKey="Fifth" section={{ key: "many", items: ["First", "Second", "Third", "Fourth"].map(item), more: [item("Fifth")] }} /></MemoryRouter>);
  const toggle = screen.getByRole("button", { name: /More/ });
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "false");
});

it("reports the track's torch state when the control remounts", () => {
  const track = { getCapabilities: () => ({ torch: true }), getSettings: () => ({ torch: true }) };
  const stream = { current: { getVideoTracks: () => [track] } as unknown as MediaStream };
  render(<CameraTorch stream={stream} ready />);
  expect(screen.getByRole("button", { name: "Turn torch off" })).toHaveAttribute("aria-pressed", "true");
});

it("names a row once even when its image repeats the row title", () => {
  render(<ListRow title="Laser cutter" href="/tool" identity={{ kind: "icon", icon: "Calendar", tone: "info" }} />);
  expect(screen.getByRole("link", { name: "Laser cutter" })).toHaveAccessibleName("Laser cutter");
});

it("retains the selection announcer when a selection is made", () => {
  const view = render(<BulkActionToolbar selectedCount={0} onClear={vi.fn()} />);
  const status = screen.getByRole("status");
  view.rerender(<BulkActionToolbar selectedCount={2} onClear={vi.fn()} />);
  expect(screen.getByRole("status")).toBe(status);
  expect(status).toHaveTextContent("2 selected");
});

it("exposes the name of the focused error summary", () => {
  render(<FormErrorSummary error={new StructuredApiError(400, { code: "invalid", name: ["Enter a name."] })} fields={{}} />);
  expect(screen.getByRole("group", { name: /check the highlighted fields/i })).toBeInTheDocument();
});

it("distinguishes a missing metric from zero", () => {
  render(<><Metric label="Failed" danger /><Metric label="Processed" value={0} /></>);
  expect(screen.getByText("—")).toBeVisible();
  expect(screen.getByText("0")).toBeVisible();
});

it("uses initials after a profile image fails", () => {
  render(<Avatar src="/photo.jpg" name="Asha Rao" />);
  fireEvent.error(screen.getByRole("img", { name: "Asha Rao" }));
  expect(screen.getByRole("img", { name: "Asha Rao" })).toHaveTextContent("AR");
});

it("allows modified arrow keys to reach the browser", () => {
  const onChange = vi.fn();
  render(<SegmentedControl label="Side" value="front" options={[{ value: "front", label: "Front" }, { value: "back", label: "Back" }]} onChange={onChange} />);
  const first = screen.getByRole("radio", { name: "Front" });
  first.focus();
  expect(fireEvent.keyDown(first, { key: "ArrowRight", altKey: true })).toBe(true);
  expect(onChange).not.toHaveBeenCalled();
  expect(first).toHaveFocus();
});

it("uses minutes for recent activity across midnight and recognises terminal request statuses", () => {
  expect(formatRelativeTime(new Date(2026, 0, 1, 23, 59), new Date(2026, 0, 2, 0, 1))).toBe("2 min ago");
  expect(statusStageLabel("expired")).toBe("Expired");
  expect(statusStageLabel("cancelled")).toBe("Cancelled");
});

it("keeps Clear search reachable when Escape is reserved for a parent control", () => {
  render(<SearchField aria-label="Find" value="alpha" onChange={vi.fn()} clearOnEscape={false} />);
  expect(screen.getByRole("button", { name: "Clear search" })).not.toHaveAttribute("tabindex", "-1");
});

it("uses the supplied page size to calculate the last page", () => {
  render(<PagePager page={1} setPage={vi.fn()} count={50} pageSize={10} />);
  expect(within(screen.getByRole("navigation")).getByText(/page 1 of 5/i)).toBeVisible();
});

it("keeps a selected section in sync with the public page hash", () => {
  window.history.replaceState(null, "", "#second");
  const props = { title: "Details", actionCard: { title: "Reserve", state: "open" } as const, state: { status: "ready" } as const };
  const view = render(<PublicDetailLayout {...props} sections={[]} />);
  view.rerender(<PublicDetailLayout {...props} sections={[
    { id: "first", label: "First", content: "One" }, { id: "second", label: "Second", content: "Two" },
  ]} />);
  expect(screen.getByRole("link", { name: "Second" })).toHaveAttribute("aria-current", "page");
  window.history.replaceState(null, "", "/");
  fireEvent(window, new HashChangeEvent("hashchange"));
  expect(screen.getByRole("link", { name: "First" })).toHaveAttribute("aria-current", "page");
});

it("focuses the flow work group and closes a finished flow without a leave guard", () => {
  const close = vi.fn();
  render(<FlowLayout title="Run" current="end" steps={[{ key: "end", label: "Finished", state: "done" }]}
    work={null} result={{ title: "Success", tone: "success", next: { label: "Continue" } }} footer={{ next: { label: "Next" } }}
    state={{ status: "ready" }} onCancel={close} leaveGuard="Leave?" />);
  expect(screen.getByRole("group", { name: "Finished" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  expect(close).toHaveBeenCalledOnce();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("focuses the first filter and lets that field consume Escape", () => {
  vi.stubGlobal("matchMedia", vi.fn((media: string) => ({
    matches: media.includes("min-width"), media, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })));
  try {
    render(<FilterPopover><input aria-label="Status filter" onKeyDown={event => {
      if (event.key === "Escape") event.preventDefault();
    }} /></FilterPopover>);
    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    const field = screen.getByRole("textbox", { name: "Status filter" });
    expect(field).toHaveFocus();
    fireEvent.keyDown(field, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "Filters" })).toBeInTheDocument();
  } finally { vi.unstubAllGlobals(); }
});


it("updates a photo caption field when the server returns a new caption", () => {
  const callbacks = { onUpload: vi.fn(), onCaption: vi.fn(), onReorder: vi.fn(), onRemove: vi.fn() };
  const show = (caption: string) => <GalleryEditor photos={[{ id: 1, url: "/photo", caption }]} maxPhotos={4} canEdit {...callbacks} />;
  const view = render(show("Before"));
  expect(screen.getByRole("textbox", { name: "Caption for photo 1" })).toHaveValue("Before");
  view.rerender(show("After"));
  expect(screen.getByRole("textbox", { name: "Caption for photo 1" })).toHaveValue("After");
});

it("does not pass the original picture through when the canvas cannot crop it", async () => {
  const NativeImage = window.Image;
  vi.stubGlobal("Image", function () {
    const img = new NativeImage();
    Object.defineProperties(img, { naturalWidth: { value: 400 }, naturalHeight: { value: 400 } });
    queueMicrotask(() => img.dispatchEvent(new Event("load")));
    return img;
  });
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL() { return "blob:test"; }
    static revokeObjectURL() { /* only the crop hook owns this URL */ }
  });
  try {
    const done = vi.fn();
    render(<PhotoCropDialog file={new File(["original"], "photo.jpg")} aspect={1} onDone={done} onCancel={vi.fn()} />);
    const use = screen.getByRole("button", { name: "Use this photo" });
    await waitFor(() => expect(use).toBeEnabled());
    fireEvent.click(use);
    expect(await screen.findByRole("alert")).toHaveTextContent("That photo couldn't be cropped.");
    expect(done).not.toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("formats completion in the specified makerspace timezone", () => {
  render(<PassState title="Attendance" timeZone="Asia/Kolkata"
    value={{ state: "completed", label: "Checked in", completedAt: "2026-10-18T23:30:00Z" }} />);
  expect(screen.getByText(/Oct 19, 2026.*5:00 AM/)).toBeVisible();
});

it("requests only the theme's artwork and blocks delight on operational paths", () => {
  chooseTheme("dark");
  try {
    const view = render(<DelightProvider enabled artwork={{ welcome: { light: "/light.svg", dark: "/dark.svg" } }}>
      <DelightArt name="welcome" /><ThemeToggle />
    </DelightProvider>);
    expect(Array.from(view.container.querySelectorAll("img")).map(img => img.getAttribute("src"))).toEqual(["/dark.svg"]);
    // The visible word stays the accessible name (WCAG 2.5.3); the action is its description.
    expect(screen.getByRole("button", { name: "Light" })).toHaveAccessibleDescription("Switch to light mode");
    expect(["/m/demo/admin", "/m/demo/stats/tv", "/m/demo/display", "/m/demo/kiosk", "/m/demo/presence"].map(eggsAllowed))
      .toEqual([false, false, false, false, false]);
  } finally { chooseTheme("light"); }
});


