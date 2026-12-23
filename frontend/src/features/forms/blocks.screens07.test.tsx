import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FormSectionHeading } from "./FormSectionHeading";
import { SectionHeadingEditor } from "./SectionHeadingEditor";
import type { FormSection, Question } from "./types";

const image = (image_url: string): FormSection => ({ id: "i", before: "q", heading: "", kind: "image", image_url, alt: "Floor plan" });
const questions: Question[] = [{ id: "q", label: "Name", type: "short_text" }];

it("links to a picture on another site instead of loading it (decision 2206)", () => {
  render(<FormSectionHeading section={image("https://elsewhere.example/a.png")} />);
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.getByRole("link", { name: "Open the image: Floor plan" })).toHaveAttribute("href", "https://elsewhere.example/a.png");
});

it("shows this site's own picture, and a link when it does not load", () => {
  vi.stubGlobal("__TENANT__", { storageOrigins: ["https://storage.test"] });
  render(<FormSectionHeading section={image("https://storage.test/a.png")} />);
  fireEvent.error(screen.getByRole("img", { name: "Floor plan" }));
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.getByRole("link", { name: "Open the image: Floor plan" })).toBeVisible();
  vi.unstubAllGlobals();
});

it("tells the author when people will get a link", () => {
  const view = render(<SectionHeadingEditor section={image("https://elsewhere.example/a.png")} questions={questions} onChange={vi.fn()} onRemove={vi.fn()} />);
  expect(screen.getByText(/This image is on another site/)).toBeVisible();
  view.rerender(<SectionHeadingEditor section={image(`${window.location.origin}/a.png`)} questions={questions} onChange={vi.fn()} onRemove={vi.fn()} />);
  expect(screen.queryByText(/This image is on another site/)).toBeNull();
});

it("offers no page break, because no form splits into pages (F12)", () => {
  render(<SectionHeadingEditor section={{ id: "h", before: "q", heading: "About" }} questions={questions} onChange={vi.fn()} onRemove={vi.fn()} />);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByText(/new page/i)).toBeNull();
});
