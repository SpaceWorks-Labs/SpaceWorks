import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { LiveAnnouncer } from "./EmptyState";
import { LiveStatus } from "./LiveStatus";
import { ANNOUNCER, announcerRegion } from "../../test/announcer";

function Result() {
  const [saved, setSaved] = useState(0);
  return <>
    <button type="button" onClick={() => setSaved(count => count + 1)}>Save</button>
    {saved ? <LiveStatus key={saved} className="text-sm">Saved {saved === 1 ? "once" : "again"}</LiveStatus> : null}
  </>;
}

describe("LiveStatus (decision 2178)", () => {
  it("hands a message that mounts with its node to the region that was already mounted", async () => {
    const { container } = render(<LiveAnnouncer><Result /></LiveAnnouncer>);
    const region = announcerRegion(container);
    expect(region).toBeEmptyDOMElement();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(region).toHaveTextContent("Saved once"));
    expect(announcerRegion(container)).toBe(region);
    const node = container.querySelector("p.text-sm");
    expect(node).toHaveAttribute("role", "status");
    expect(node).toHaveAttribute("aria-live", "off");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(region).toHaveTextContent("Saved again"));
  });

  it("takes a message back out of the region once it leaves the screen, so nothing stale is left to read", async () => {
    function Notice() {
      const [shown, setShown] = useState(true);
      return <>
        <button type="button" onClick={() => setShown(false)}>Dismiss</button>
        {shown ? <LiveStatus>Contact the makerspace</LiveStatus> : <p>Pick up at the space</p>}
      </>;
    }
    const { container } = render(<LiveAnnouncer><Notice /></LiveAnnouncer>);
    const region = announcerRegion(container);
    await waitFor(() => expect(region).toHaveTextContent("Contact the makerspace"));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(region).toBeEmptyDOMElement();
    expect(screen.queryByText("Contact the makerspace")).toBeNull();
  });

  it("speaks the message, not its buttons, an alert inside it or hidden text (aud-a11y-r2 F5)", async () => {
    const { container } = render(<LiveAnnouncer><LiveStatus as="div"><p>Pass checked.</p><button type="button">Dismiss</button>
      <p role="alert">Waiver missing.</p><span aria-hidden="true">✓</span><select aria-label="Desk"><option>North</option></select></LiveStatus></LiveAnnouncer>);
    await waitFor(() => expect(announcerRegion(container).textContent?.trim()).toBe("Pass checked."));
  });

  it("is an alert, read by itself and never sent to the announcer, when it says so", async () => {
    const { container } = render(<LiveAnnouncer><LiveStatus alert>Could not save.</LiveStatus></LiveAnnouncer>);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not save.");
    await new Promise(resolve => setTimeout(resolve, 30));
    expect(announcerRegion(container)).toBeEmptyDOMElement();
  });

  it("reads two paragraphs as two sentences", async () => {
    const { container } = render(<LiveAnnouncer><LiveStatus as="div"><p>Fees waived.</p><p>{1} refund case opened</p></LiveStatus></LiveAnnouncer>);
    await waitFor(() => expect(announcerRegion(container).textContent?.trim()).toBe("Fees waived. 1 refund case opened"));
  });

  it("is its own polite region with no announcer above it", () => {
    render(<LiveStatus as="div">Done</LiveStatus>);
    const node = screen.getByRole("status");
    expect(node.tagName).toBe("DIV");
    expect(node).not.toHaveAttribute("aria-live");
    expect(node).toHaveTextContent("Done");
  });

  it("passes a ref through for a result that takes focus", () => {
    const ref = { current: null as HTMLElement | null };
    render(<LiveStatus ref={ref} tabIndex={-1}>Booked</LiveStatus>);
    expect(ref.current).toBe(screen.getByText("Booked"));
  });

  it("an independent announcer keeps its own region inside a nested layer", async () => {
    const { container } = render(<LiveAnnouncer><div data-testid="layer"><LiveAnnouncer independent>
      <LiveStatus>Inside the dialog</LiveStatus></LiveAnnouncer></div></LiveAnnouncer>);
    const inner = announcerRegion(screen.getByTestId("layer"));
    await waitFor(() => expect(inner).toHaveTextContent("Inside the dialog"));
    expect(container.querySelectorAll(ANNOUNCER)).toHaveLength(2);
  });
});
