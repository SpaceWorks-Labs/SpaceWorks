// screens-06: shared components. Stacking, sticky and touch need a browser; the steps are in the response file.
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { KioskPin } from "../layouts/KioskPin";
import { FilterPopover } from "../layouts/FilterPopover";
import { ListLayout } from "../layouts/ListLayout";
import { PhotoPicker } from "../photo-crop/PhotoPicker";
import { ConfirmDialog } from "./ConfirmDialog";
import { GalleryEditor } from "./GalleryEditor";
import { Modal } from "./Modal";
import { OverflowMenu } from "./OverflowMenu";
import { RelativeTime } from "./RelativeTime";
import { SettingsRow } from "./SettingsRow";
import { ToastHost } from "./ToastHost";
import { clearToasts, toast } from "./toastStore";

const layer = (node: Element | null) => Number(/(?:^|\s)z-\[?(\d+)/.exec(node?.closest("[class*='z-']")?.className ?? "")?.[1] ?? 0);
afterEach(() => { act(() => clearToasts()); });

it("F4: Undo sits above an open dialog and Tab reaches it", () => {
  const undo = vi.fn();
  const { container } = render(<><ToastHost /><Modal open title="Add a tool" onClose={vi.fn()}><input aria-label="Name" /></Modal></>);
  act(() => { toast("Archived", { undo }); });
  const button = screen.getByRole("button", { name: "Undo" });
  expect(container).not.toContainElement(button);
  expect(layer(button)).toBeGreaterThan(100);
  const close = screen.getByRole("button", { name: "Close dialog" });
  close.focus();
  fireEvent.keyDown(close, { key: "Tab" });
  expect(button).toHaveFocus();
  fireEvent.keyDown(button, { key: "Tab", shiftKey: true });
  expect(close).toHaveFocus();
  const dismiss = screen.getByRole("button", { name: "Dismiss" });
  dismiss.focus();
  fireEvent.keyDown(dismiss, { key: "Tab" });
  expect(screen.getByRole("textbox", { name: "Name" })).toHaveFocus();
  fireEvent.click(button);
  expect(undo).toHaveBeenCalledOnce();
  expect(screen.getByRole("dialog", { name: "Add a tool" })).toBeInTheDocument();
});

it("F7: a refused PIN is emptied and the next one is sent", () => {
  const onSubmit = vi.fn();
  const pin = (pending: boolean, error?: string) => <KioskPin title="Desk" helper="Help" onSubmit={onSubmit} pending={pending} error={error} />;
  const view = render(pin(false));
  const field = () => screen.getByLabelText<HTMLInputElement>("Station PIN");
  const send = (value: string) => { fireEvent.change(field(), { target: { value } }); fireEvent.submit(field().form!); };
  send("11111111");
  view.rerender(pin(true));
  view.rerender(pin(false, "Wrong PIN."));
  expect(field()).toHaveValue("");
  expect(field()).toHaveFocus();
  send("22222222");
  view.rerender(pin(true, "Wrong PIN."));
  view.rerender(pin(false, "Wrong PIN."));
  expect(field()).toHaveValue("");
  expect(onSubmit.mock.calls).toEqual([["11111111"], ["22222222"]]);
});

it("F8: the bulk bar's own wrapper sticks from tablet up, below the top bar", () => {
  render(<ListLayout header={{ title: "Items" }} state={{ status: "ready" }} body={{ kind: "rows", rows: <p>Row</p> }} empty={{ message: "None" }}
    bulkBar={{ count: 2, actions: [{ label: "Archive", onClick: vi.fn() }], onClear: vi.fn() }} />);
  const wrapper = screen.getByRole("button", { name: "Archive" }).closest(".fixed");
  expect(wrapper).toHaveClass("md:sticky");
  expect(wrapper?.className).toContain("md:top-[calc(var(--shell-top-offset,0px)");
});

describe("F9: the row menu", () => {
  const show = vi.fn();
  afterEach(() => { Reflect.deleteProperty(HTMLElement.prototype, "showPopover"); vi.restoreAllMocks(); });
  it.each([["below its button", 100, 152], ["above it when there is no room below", 700, 492]])("opens in the browser's top layer %s", (_name, top, expected) => {
    Object.defineProperty(HTMLElement.prototype, "showPopover", { configurable: true, value: show });
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(256);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(200);
    vi.spyOn(document.documentElement, "clientWidth", "get").mockReturnValue(1000);
    vi.spyOn(document.documentElement, "clientHeight", "get").mockReturnValue(768);
    render(<div className="overflow-x-auto"><OverflowMenu actions={[{ label: "Archive", onClick: vi.fn() }]} /></div>);
    const button = screen.getByRole("button", { name: "More actions" });
    vi.spyOn(button, "getBoundingClientRect").mockReturnValue({ left: 856, right: 900, top, bottom: top + 44 } as DOMRect);
    fireEvent.click(button);
    const menu = screen.getByRole("menu", { hidden: true }); // jsdom keeps a popover hidden: it has no top layer
    expect(menu).toHaveAttribute("popover", "manual");
    expect(show).toHaveBeenCalled();
    expect(menu).toHaveStyle({ position: "fixed", left: "644px", top: `${expected}px` });
    expect(screen.getByRole("menuitem", { name: "Archive", hidden: true })).toHaveFocus();
  });
});

it("F14: a row without a control has no label element but keeps its group name", () => {
  const { container } = render(<SettingsRow label="Version">1.0.0</SettingsRow>);
  expect(container.querySelector("label")).toBeNull();
  expect(screen.getByRole("group", { name: "Version" })).toHaveTextContent("1.0.0");
});

it("F18: a long dialog title keeps the close button's room at every width", () => {
  render(<Modal open title="A very long name" onClose={vi.fn()}>Body</Modal>);
  const bar = screen.getByRole("heading", { name: "A very long name" }).parentElement!;
  expect(bar).toHaveClass("pr-16");
  expect(bar.className).not.toMatch(/sm:(px|pr|p)-/);
});

it("F19, F22: German gets its own words, with the noun and plural it needs", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "de", messages: {
    [generateMessageId("in {days, plural, one {# day} other {# days}}")]: ["in ", ["days", "plural", { one: ["#", " Tag"], other: ["#", " Tagen"] }]],
    [generateMessageId("{days, plural, one {in # day} other {in # days}}")]: [["days", "plural", { one: ["in ", "#", " Tag"], other: ["in ", "#", " Tagen"] }]],
    [generateMessageId("tomorrow")]: "Morgen früh",
    [generateMessageId("Choose a photo")]: "Foto auswählen",
  } });
  try {
    render(<><RelativeTime inline date="2026-10-17T12:00:00" now="2026-10-15T12:00:00" /><RelativeTime inline date="2026-10-16T12:00:00" now="2026-10-15T12:00:00" />
      <PhotoPicker aspect={1} onPhoto={vi.fn()} /></>);
    expect(screen.getByText("in 2 Tagen")).toBeInTheDocument();
    expect(screen.getByText("Morgen früh")).toBeInTheDocument();
    expect(screen.getByText("Foto auswählen")).toBeInTheDocument();
  } finally { i18n.activate(locale); }
});

it("F22: the gallery's hidden file input is not a second, unnamed tab stop", () => {
  const { container } = render(<GalleryEditor photos={[]} maxPhotos={3} canEdit onUpload={vi.fn()} onCaption={vi.fn()} onReorder={vi.fn()} onRemove={vi.fn()} />);
  const input = container.querySelector("input[type=file]");
  expect(input).toHaveAttribute("tabindex", "-1");
  expect(input).toHaveAttribute("aria-hidden", "true");
});

it("S1: a running confirm says so", () => {
  render(<ConfirmDialog open title="Delete?" message="Gone for good." confirmLabel="Delete" pending onConfirm={vi.fn()} onCancel={vi.fn()} />);
  expect(screen.getAllByText("Working…")[0]).toBeVisible();
  expect(screen.getByRole("button", { name: "Delete" })).toHaveAttribute("aria-busy", "true");
});

it("S5: the filter panel closes when focus moves past it", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }));
  try {
    render(<><FilterPopover><input aria-label="Status" /></FilterPopover><button type="button">After</button></>);
    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    expect(screen.getByRole("textbox", { name: "Status" })).toHaveFocus();
    act(() => screen.getByRole("button", { name: "After" }).focus());
    expect(screen.getByRole("button", { name: "Filters" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: "After" })).toHaveFocus();
  } finally { vi.unstubAllGlobals(); }
});
