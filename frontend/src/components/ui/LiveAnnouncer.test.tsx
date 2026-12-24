import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode, useState, type ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { ANNOUNCER, announcerRegion, listenToAnnouncer } from "../../test/announcer";
import { DetailDrawer } from "./DetailDrawer";
import { EmptyState, LiveAnnouncer } from "./EmptyState";
import { LiveStatus } from "./LiveStatus";
import { Modal } from "./Modal";

// aud-a11y-r2 F1, F3, F7: each test reads what the region is really asked to say, so a silent announcer cannot pass.
const frame = () => new Promise(resolve => setTimeout(resolve, 30));

function Saver() {
  const [saved, setSaved] = useState(0);
  return <>
    <button type="button" onClick={() => setSaved(count => count + 1)}>Save</button>
    {saved ? <LiveStatus key={saved}>Saved {saved === 1 ? "once" : "again"}</LiveStatus> : null}
  </>;
}

function Shown({ items }: { items: string[] }) {
  return <>{items.map(item => <LiveStatus key={item}>{item}</LiveStatus>)}</>;
}

describe("LiveAnnouncer under StrictMode", () => {
  it("reads each message once on a page", async () => {
    render(<StrictMode><LiveAnnouncer><Saver /></LiveAnnouncer></StrictMode>);
    const log = listenToAnnouncer();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(log.said).toEqual(["Saved once"]));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(log.said).toEqual(["Saved once", "Saved again"]));
    expect(log.holds()).toEqual(["Saved again"]);
  });

  it.each([
    ["Modal", (body: ReactNode) => <Modal open title="Waive fees" onClose={() => undefined}>{body}</Modal>],
    ["DetailDrawer", (body: ReactNode) => <DetailDrawer open title="Loan" onClose={() => undefined}>{body}</DetailDrawer>],
  ])("reads a message inside a %s from the region in its own layer", async (_name, layer) => {
    render(<StrictMode><LiveAnnouncer>{layer(<Saver />)}</LiveAnnouncer></StrictMode>);
    const dialog = await screen.findByRole("dialog");
    const pageRegion = document.querySelectorAll<HTMLElement>(ANNOUNCER)[0];
    expect(dialog.contains(pageRegion)).toBe(false);
    const page = listenToAnnouncer(pageRegion);
    const inside = listenToAnnouncer(announcerRegion(dialog));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(inside.said).toEqual(["Saved once"]));
    await frame();
    expect(page.said).toEqual([]);
  });

  it("reads an empty state once and takes it back when the list fills", async () => {
    function List({ rows }: { rows: string[] }) {
      return rows.length ? <ul>{rows.map(row => <li key={row}>{row}</li>)}</ul> : <EmptyState message="No requests here yet" />;
    }
    const view = render(<StrictMode><LiveAnnouncer><List rows={[]} /></LiveAnnouncer></StrictMode>);
    const log = listenToAnnouncer();
    await waitFor(() => expect(log.said).toEqual(["No requests here yet"]));
    view.rerender(<StrictMode><LiveAnnouncer><List rows={["Drill"]} /></LiveAnnouncer></StrictMode>);
    expect(log.holds()).toEqual([]);
    await frame();
    expect(log.said).toEqual(["No requests here yet"]);
  });
});

describe("LiveAnnouncer with several messages", () => {
  it("keeps a first message that a second one follows a few frames later", async () => {
    const view = render(<LiveAnnouncer><Shown items={["Payment recorded."]} /></LiveAnnouncer>);
    const log = listenToAnnouncer();
    await waitFor(() => expect(log.holds()).toEqual(["Payment recorded."]));
    await frame();
    view.rerender(<LiveAnnouncer><Shown items={["Payment recorded.", "Receipt sent."]} /></LiveAnnouncer>);
    await waitFor(() => expect(log.holds()).toEqual(["Payment recorded.", "Receipt sent."]));
    expect(log.said).toEqual(["Payment recorded.", "Receipt sent."]);
  });

  it("keeps a neighbour when one of two messages from the same frame leaves, without reading it again", async () => {
    const view = render(<LiveAnnouncer><Shown items={["Saving…", "3 tools scanned"]} /></LiveAnnouncer>);
    const log = listenToAnnouncer();
    await waitFor(() => expect(log.holds()).toEqual(["Saving…", "3 tools scanned"]));
    view.rerender(<LiveAnnouncer><Shown items={["3 tools scanned"]} /></LiveAnnouncer>);
    expect(log.holds()).toEqual(["3 tools scanned"]);
    await frame();
    expect(log.said).toEqual(["Saving…", "3 tools scanned"]);
  });

  it("takes back only the message that left, not one that contains its text", async () => {
    const view = render(<LiveAnnouncer><Shown items={["1 match", "11 matches"]} /></LiveAnnouncer>);
    await waitFor(() => expect(announcerRegion().children).toHaveLength(2));
    view.rerender(<LiveAnnouncer><Shown items={["11 matches"]} /></LiveAnnouncer>);
    expect(listenToAnnouncer().holds()).toEqual(["11 matches"]);
  });

  it("reads the same text again when it is shown again", async () => {
    const view = render(<LiveAnnouncer><Shown items={["Scanned Drill"]} /></LiveAnnouncer>);
    const log = listenToAnnouncer();
    await waitFor(() => expect(log.said).toEqual(["Scanned Drill"]));
    view.rerender(<LiveAnnouncer><Shown items={[]} /></LiveAnnouncer>);
    await act(frame);
    view.rerender(<LiveAnnouncer><Shown items={["Scanned Drill"]} /></LiveAnnouncer>);
    await waitFor(() => expect(log.said).toEqual(["Scanned Drill", "Scanned Drill"]));
  });
});
