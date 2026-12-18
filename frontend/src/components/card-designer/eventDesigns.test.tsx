// EVENT-DESIGNS (decision 999): event badges and ID cards keep the front-and-back studio, tickets and passes are front only,
// the check-in QR is a QR to every studio rule, and the live event fields fit the right designs.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CanvasToolbar } from "./CanvasToolbar";
import { newLayer } from "./designDocument";
import { doc, layer, side } from "./designerFixtures.test";
import { fieldsFor } from "./dataFields";
import { forDomain, isFrontOnly } from "./frontOnly";
import { isQrKind } from "./qrKinds";
import { CanvasBar } from "./StudioChrome";

const view = { side: "front" as const, showGrid: false, gridMm: 1, showRulers: true };
const bar = (document = doc([layer()]), frontOnly = false) =>
  render(<CanvasBar document={document} view={view} onView={() => undefined} onDocument={() => undefined} canEdit frontOnly={frontOnly} />);
const editing = () => ({ canEdit: true, align: vi.fn(), distribute: vi.fn(), restack: vi.fn(), group: vi.fn(), ungroup: vi.fn(), toggleFlag: vi.fn(),
  flip: vi.fn(), copyStyle: vi.fn(), pasteStyle: vi.fn(), setPainterSticky: vi.fn(), painter: null, enableBack: vi.fn(),
  copyLayoutToOtherSide: vi.fn(), mirrorDecorationToOtherSide: vi.fn() }) as never;

describe("which designs have a back", () => {
  it("only a ticket or pass is front only; badges, ID cards and every other domain keep both sides", () => {
    expect(isFrontOnly("event_ticket")).toBe(true);
    for (const domain of ["event_card", "member_cards", "id_programme", "staff_cards", undefined]) expect(isFrontOnly(domain)).toBe(false);
  });

  it("an older two-sided ticket shows front only; anything else comes back untouched", () => {
    const two = doc([layer()], [layer()]);
    expect(forDomain(two, "event_ticket").back_enabled).toBe(false);
    expect(forDomain(two, "event_ticket").back).toBe(two.back);   // switched off, nothing deleted
    expect(forDomain(two, "event_card")).toBe(two);
    const one = doc([layer()]);
    expect(forDomain(one, "event_ticket")).toBe(one);
  });
});

describe("the side controls", () => {
  it("a badge or ID card shows the side switch and the Two-sided option", () => {
    bar();
    expect(screen.getByRole("radiogroup", { name: "Side" })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Two-sided" })).toBeTruthy();
  });

  it("a ticket has no side switch and no Two-sided option, and keeps its other options", () => {
    bar(doc([layer()]), true);
    expect(screen.queryByRole("radiogroup", { name: "Side" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Two-sided" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Black and white" })).toBeTruthy();
  });

  it("a ticket's toolbar offers no Add a back, no both-sides view and no copy-to-back", () => {
    const one = doc([layer()]);
    render(<CanvasToolbar side={one.front} selection={[]} editing={editing()} document={one} sideName="front" frontOnly />);
    expect(screen.queryByText("Add a back:")).toBeNull();
    expect(screen.queryByRole("button", { name: "Copy of the front layout" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Show both sides" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Copy layout to back" })).toBeNull();
  });

  it("a badge's toolbar still offers Add a back, then both-sides, copy and mirror once the back exists", () => {
    const one = doc([layer()]);
    const { unmount } = render(<CanvasToolbar side={one.front} selection={[]} editing={editing()} document={one} sideName="front" />);
    fireEvent.click(screen.getByRole("button", { name: "Front decoration, mirrored" }));
    unmount();
    const two = doc([layer()], [layer()]);
    render(<CanvasToolbar side={two.front} selection={[]} editing={editing()} document={two} sideName="front" onBoth={() => undefined} />);
    expect(screen.getByRole("button", { name: "Show both sides" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy layout to back" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mirror decoration on back" })).toBeTruthy();
  });
});

describe("the check-in QR", () => {
  it("is a QR layer: square, at least the stock's scan size, never a placeholder logo", () => {
    expect(["desk_qr", "verify_qr", "checkin_qr"].every(isQrKind)).toBe(true);
    expect(isQrKind("text")).toBe(false);
    const made = newLayer("checkin_qr", side([]), "cr80-portrait");
    expect(made.kind).toBe("checkin_qr");
    expect(made.w_mm).toBe(made.h_mm);
    expect(made.w_mm).toBeGreaterThan(10);
  });
});

describe("the live event fields", () => {
  const keys = (domain: string) => fieldsFor([], domain).map((field) => field.key);
  it("badges and tickets offer date, time, venue, ticket type, seat and zone; member cards do not", () => {
    for (const domain of ["event_card", "event_ticket"]) expect(keys(domain)).toEqual(expect.arrayContaining(["date", "time", "venue", "ticket_type", "seat", "zone", "name", "role", "organisation", "event"]));
    for (const tag of ["date", "venue", "ticket_type", "seat", "zone"]) expect(keys("member_cards")).not.toContain(tag);
  });
  it("price and order number stay on tickets", () => {
    expect(keys("event_ticket")).toEqual(expect.arrayContaining(["price", "order"]));
    expect(keys("event_card")).not.toContain("price");
  });
});
