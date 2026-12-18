import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { emptyDocument, newSection } from "./documentDefaults";
import { applyTemplate, pageTemplates } from "./pageTemplates";
import { PageTemplatePicker } from "./PageTemplatePicker";
import { PublicPageSections } from "./PublicPageSections";
import { PublicPageHero } from "./PublicPageHero";
import { safeEmbed } from "./PublicPageExtraSections";
import { PageSectionsEditor } from "./PageSectionsEditor";
import type { PageDocument, PageSection, PublicPageProjection, PublicPageSection, SectionType } from "./pageTypes";

vi.mock("./PageImage", () => ({ PageImage: ({ alt }: { alt: string }) => <span>img:{alt}</span> }));

const image = (_url: string, alt: string) => <span>img:{alt}</span>;
const show = (sections: unknown[]) => render(<MemoryRouter><PublicPageSections sections={sections as PublicPageSection[]} image={image} /></MemoryRouter>);
const row = (type: string, payload: unknown) => ({ id: `${type}-1`, type, enabled: true, payload });

describe("live counts", () => {
  it("shows a suppressed figure as Fewer than 5 and a real one as a number", () => {
    show([row("live_counts", { title: "Now", metrics: [{ key: "members", value: null, suppressed: true }, { key: "items_available", value: 12, suppressed: false }] })]);
    expect(screen.getByText("Fewer than 5")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("Active members")).toBeInTheDocument();
  });
  it("renders nothing when the server returns no metrics", () => {
    show([row("live_counts", { title: "Now", metrics: [] })]);
    expect(screen.queryByRole("heading")).toBeNull();
  });
});

describe("video embed", () => {
  it("embeds only privacy-mode YouTube and Vimeo URLs", () => {
    expect(safeEmbed("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")).toBeTruthy();
    expect(safeEmbed("https://player.vimeo.com/video/123?dnt=1")).toBeTruthy();
    for (const bad of ["https://www.youtube.com/embed/dQw4w9WgXcQ", "https://player.vimeo.com/video/123", "https://evil.test/embed/dQw4w9WgXcQ",
      "http://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "javascript:alert(1)", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ/../x"]) expect(safeEmbed(bad)).toBeNull();
  });
  it("renders a sandboxed iframe, or nothing for a bad URL", () => {
    const { container, unmount } = show([row("video", { title: "Tour", embed_url: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ" })]);
    const frame = container.querySelector("iframe")!;
    expect(frame.getAttribute("src")).toBe("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ");
    expect(frame.getAttribute("sandbox")).toContain("allow-scripts");
    expect(frame.getAttribute("title")).toBe("Tour");
    unmount();
    expect(show([row("video", { title: "Tour", embed_url: "https://evil.test/x" })]).container.querySelector("iframe")).toBeNull();
  });
});

describe("other new sections", () => {
  it("renders timeline, image and text, downloads and card showcase", () => {
    show([
      row("timeline", { title: "History", entries: [{ id: "a", when: "2020", heading: "Founded", body: "We began." }] }),
      row("image_text", { title: "Story", image: { url: "/x", alt: "Workshop" }, image_side: "right", markdown: "Hello **there**" }),
      row("downloads", { title: "Files", entries: [{ id: "d1", label: "Handbook", kind: "link", url: "https://a.test/h.pdf" }, { id: "d2", label: "Poster", kind: "asset", url: "/api/v1/p/" }] }),
      row("card_showcase", { title: "Cards", items: [{ url: "/c", alt: "Gold card", name: "Gold", caption: "Sample" }] }),
    ]);
    expect(screen.getByText("Founded")).toBeInTheDocument();
    expect(screen.getByText("img:Workshop")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Handbook" })).toHaveAttribute("href", "https://a.test/h.pdf");
    expect(screen.getByText("img:Poster")).toBeInTheDocument();
    expect(screen.getByText("Gold")).toBeInTheDocument();
  });
  it("does not render the hero as a body section", () => {
    show([row("hero", { title: "", headline: "Hello", subheadline: "", cta_label: "Join", cta_url: "https://a.test" })]);
    expect(screen.queryByText("Hello")).toBeNull();
  });
});

describe("hero in the page header", () => {
  const page = (sections: unknown[]) => ({ kind: "makerspace", title: "Lab", description: "Plain description", cover: null, publication_token: "t", sections } as unknown as PublicPageProjection);
  it("keeps the existing header for a page without a hero section", () => {
    render(<MemoryRouter><PublicPageHero page={page([])} /></MemoryRouter>);
    expect(screen.getByText("Plain description")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Join" })).toBeNull();
  });
  it("shows the headline, sub-line and a safe call-to-action", () => {
    render(<MemoryRouter><PublicPageHero page={page([row("hero", { title: "", headline: "Make things", subheadline: "Open every day", cta_label: "Join", cta_url: "https://a.test/join" })])} /></MemoryRouter>);
    expect(screen.getByText("Make things")).toBeInTheDocument();
    expect(screen.getByText("Open every day")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Join" })).toHaveAttribute("href", "https://a.test/join");
  });
});

describe("templates", () => {
  const allowed: SectionType[] = ["hero", "about", "live_counts", "upcoming_events", "location", "gallery", "image_text", "card_showcase", "video"];
  it("adds only allowed, missing sections and keeps existing content", () => {
    const about = { ...newSection("about"), payload: { title: "Mine", markdown: "keep me" } } as PageSection;
    const doc: PageDocument = { ...emptyDocument(), sections: [about] };
    const next = applyTemplate(doc, pageTemplates().find(row => row.key === "welcome")!, allowed);
    expect(next.sections[0]).toBe(about);
    expect(next.sections.map(row => row.type)).toEqual(["about", "hero", "live_counts", "upcoming_events", "location"]);
    expect(applyTemplate(doc, pageTemplates().find(row => row.key === "community")!, ["about"]).sections).toHaveLength(1);
  });
  it("respects the section limit", () => {
    const doc: PageDocument = { ...emptyDocument(), sections: [newSection("about")] };
    expect(applyTemplate(doc, pageTemplates()[0], allowed, 2).sections).toHaveLength(2);
  });
  it("applies from the picker", () => {
    let latest: PageDocument = emptyDocument();
    function Harness() {
      const [doc, setDoc] = useState<PageDocument>(emptyDocument());
      latest = doc;
      return <PageTemplatePicker document={doc} allowed={allowed} disabled={false} onChange={setDoc} />;
    }
    render(<Harness />);
    fireEvent.change(screen.getByLabelText("Start from a template"), { target: { value: "showcase" } });
    fireEvent.click(screen.getByRole("button", { name: "Add template sections" }));
    expect(latest.sections.map(row => row.type)).toEqual(["hero", "image_text", "gallery", "card_showcase", "video"]);
  });
});

describe("editor forms", () => {
  it("edits a hero and a video section", () => {
    let latest: PageDocument = { ...emptyDocument(), sections: [newSection("hero"), newSection("video")] };
    function Harness() {
      const [doc, setDoc] = useState<PageDocument>(latest);
      latest = doc;
      return <MemoryRouter><PageSectionsEditor document={doc} assets={[]} allowed={["hero", "video"]} required={[]} kind="makerspace" disabled={false} onChange={setDoc} /></MemoryRouter>;
    }
    render(<Harness />);
    fireEvent.change(screen.getByLabelText("Headline"), { target: { value: "Hi" } });
    fireEvent.change(screen.getByLabelText("YouTube or Vimeo link"), { target: { value: "https://youtu.be/dQw4w9WgXcQ" } });
    expect((latest.sections[0].payload as { headline: string }).headline).toBe("Hi");
    expect((latest.sections[1].payload as { url: string }).url).toBe("https://youtu.be/dQw4w9WgXcQ");
  });
  it("allows a second image and text section but only one video", () => {
    const doc: PageDocument = { ...emptyDocument(), sections: [newSection("image_text"), newSection("video")] };
    render(<MemoryRouter><PageSectionsEditor document={doc} assets={[]} allowed={["image_text", "video"]} required={[]} kind="makerspace" disabled={false} onChange={() => undefined} /></MemoryRouter>);
    const options = Array.from(screen.getByLabelText("New section").querySelectorAll("option")).map(option => option.textContent);
    expect(options).toContain("Image and text");
    expect(options).not.toContain("Video");
  });
});
