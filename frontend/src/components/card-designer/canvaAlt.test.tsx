// Card Studio lane L4: alt text. The field caps at 120 characters and keeps the document sparse, and the Checks panel warns
// (non-blocking) about every visible image or logo without it, on the front and on an enabled back.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AltTextField, MAX_ALT } from "./AltTextField";
import { doc, layer } from "./designerFixtures.test";
import { altTextCheck } from "./preflightAlt";
import { preflightChecks, inspectorSections } from "./studioRegistry/inspector";

describe("the alt text field", () => {
  it("shows the current text and the count", () => {
    render(<AltTextField value="Space logo" onChange={vi.fn()} />);
    expect((screen.getByLabelText("Alt text") as HTMLInputElement).value).toBe("Space logo");
    expect(screen.getByText(/10\/120/)).toBeTruthy();
  });

  it("caps what is typed at 120 characters", () => {
    const onChange = vi.fn();
    render(<AltTextField value="" onChange={onChange} />);
    expect((screen.getByLabelText("Alt text") as HTMLInputElement).maxLength).toBe(MAX_ALT);
    fireEvent.change(screen.getByLabelText("Alt text"), { target: { value: "x".repeat(150) } });
    expect(onChange).toHaveBeenCalledWith("x".repeat(120));
  });

  it("clears to undefined, so an emptied field leaves no alt key in the document", () => {
    const onChange = vi.fn();
    render(<AltTextField value="Logo" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Alt text"), { target: { value: "" } });
    expect(onChange).toHaveBeenCalledWith(undefined);
  });

  it("is disabled with a locked layer or a read-only design", () => {
    render(<AltTextField value="" disabled onChange={vi.fn()} />);
    expect((screen.getByLabelText("Alt text") as HTMLInputElement).disabled).toBe(true);
  });
});

describe("the alt-text preflight warning", () => {
  it("warns, without blocking, for an image or logo with no alt text", () => {
    const issues = altTextCheck(doc([layer({ id: "a", kind: "image", name: "Banner" }), layer({ id: "b", kind: "logo" })]));
    expect(issues.map((issue) => [issue.layerId, issue.severity, issue.side])).toEqual([["a", "warn", "front"], ["b", "warn", "front"]]);
    expect(issues[0].message).toContain("Banner");
    expect(issues[0].message).toContain("alt text");
  });

  it("is quiet for a picture that has alt text, a hidden layer, or a layer that is not a picture", () => {
    const issues = altTextCheck(doc([layer({ kind: "image", alt: "A kite" }), layer({ kind: "image", hidden: true }), layer({ kind: "shape" }),
      layer({ kind: "text" }), layer({ kind: "image", alt: "   " })]));
    expect(issues).toHaveLength(1);  // only the one whose alt text is blank
  });

  it("checks the back side when it is enabled, and ignores a disabled back", () => {
    const enabled = doc([], [layer({ id: "back-image", kind: "image" })]);
    expect(altTextCheck(enabled).map((issue) => [issue.layerId, issue.side])).toEqual([["back-image", "back"]]);
    expect(altTextCheck({ ...enabled, back_enabled: false })).toEqual([]);
  });

  it("gives every issue a unique id so the Checks panel can list and select it", () => {
    const issues = altTextCheck(doc([layer({ id: "x", kind: "image" })], [layer({ id: "x", kind: "image" })]));
    expect(new Set(issues.map((issue) => issue.id)).size).toBe(2);
  });

  it("joins the Checks panel through the preflight registry", () => {
    const issues = preflightChecks().flatMap((check) => check(doc([layer({ kind: "image" })]), { assetColours: {} }));
    expect(issues.some((issue) => issue.id.startsWith("alt:front:"))).toBe(true);
  });
});

describe("the alt text inspector section", () => {
  it("applies to images, logos, photos and icons", () => {
    const section = inspectorSections().find((item) => item.id === "alt-text")!;
    for (const kind of ["image", "logo", "photo", "icon"]) expect(section.applies(layer({ kind: kind as never }))).toBe(true);
    for (const kind of ["text", "shape", "desk_qr"]) expect(section.applies(layer({ kind: kind as never }))).toBe(false);
  });
});
