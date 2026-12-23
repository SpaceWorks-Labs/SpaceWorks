import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { LiveAnnouncer } from "./EmptyState";
import { LiveStatus } from "./LiveStatus";

/** The announcer's own region: always mounted, `aria-atomic`, and the only one that is live. */
function announcerRegion(container: HTMLElement) {
  const region = container.querySelector<HTMLElement>('span.sr-only[role="status"][aria-atomic="true"]');
  if (!region) throw new Error("no LiveAnnouncer region");
  return region;
}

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

  it("reads two paragraphs as two sentences", async () => {
    const { container } = render(<LiveAnnouncer><LiveStatus as="div"><p>Fees waived.</p><p>{1} refund case opened</p></LiveStatus></LiveAnnouncer>);
    await waitFor(() => expect(announcerRegion(container).textContent).toBe("Fees waived. 1 refund case opened"));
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
    expect(container.querySelectorAll('span.sr-only[aria-atomic="true"]')).toHaveLength(2);
  });
});
