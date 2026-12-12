import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Makerspace } from "../../types/inventory";
import { LandingHero } from "./LandingHero";
import { SpaceCard, spaceTileTone } from "./SpaceCard";
import { SpaceWorksDemo } from "./SpaceWorksDemo";

const delight = vi.hoisted(() => ({ enabled: true }));
vi.mock("../../components/delight/Artwork", () => ({ DelightArt: () => null }));
vi.mock("../../components/delight/DelightProvider", () => ({ useDelight: () => ({ enabled: delight.enabled }) }));

const space = { slug: "tinkerspace", name: "Tinkerspace", public_code: "TNK-01", location: "12 Mill Road", map_url: null,
  cover_image_url: null, logo_url: null } as unknown as Makerspace;

describe("LandingHero", () => {
  it("reports how many spaces are shown and clears a search with one press", () => {
    const onSearch = vi.fn();
    render(<LandingHero search="tink" onSearch={onSearch} shown={1} total={4} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Less searching.");
    expect(screen.getByText("1 / 4 spaces")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(onSearch).toHaveBeenCalledWith("");
  });

  it("offers no clear button while the search is empty and says '1 space' in the singular", () => {
    render(<LandingHero search="" onSearch={vi.fn()} shown={1} total={1} />);
    expect(screen.queryByRole("button", { name: "Clear search" })).toBeNull();
    expect(screen.getByText("1 / 1 space")).toBeVisible();
  });
});

describe("SpaceCard", () => {
  it("links the whole card to the space overview and shows its code and location", () => {
    render(<MemoryRouter><SpaceCard space={space} /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Open makerspace Tinkerspace" })).toHaveAttribute("href", "/m/tinkerspace");
    expect(screen.getByText("TNK-01")).toBeVisible();
    expect(screen.getByText("12 Mill Road")).toBeVisible();
  });

  it("uses the banner image when there is one and a stable letter tile when there is not", () => {
    const { container, rerender } = render(<MemoryRouter><SpaceCard space={space} /></MemoryRouter>);
    expect(container.querySelector("[data-tile]")).not.toBeNull();
    expect(container.querySelector("img[alt='Tinkerspace banner']")).toBeNull();
    rerender(<MemoryRouter><SpaceCard space={{ ...space, cover_image_url: "https://example.org/c.png" } as Makerspace} /></MemoryRouter>);
    expect(screen.getByAltText("Tinkerspace banner")).toHaveAttribute("src", "https://example.org/c.png");
    expect(container.querySelector("[data-tile]")).toBeNull();
  });

  it("picks the same tile tone for the same slug every time", () => {
    expect(spaceTileTone("tinkerspace")).toBe(spaceTileTone("tinkerspace"));
    expect(["success", "info", "warn", "accent"]).toContain(spaceTileTone("anything"));
  });
});

describe("SpaceWorksDemo", () => {
  beforeEach(() => { delight.enabled = true; });

  it("issues the sample box locally and resets it", () => {
    render(<SpaceWorksDemo />);
    expect(screen.getByRole("status")).toHaveTextContent("On shelf");
    expect(screen.getByRole("button", { name: "Reset demo" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Scan sample box" }));
    expect(screen.getByRole("status")).toHaveTextContent("Issued");
    expect(screen.getByRole("button", { name: "Scan sample box" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Reset demo" }));
    expect(screen.getByRole("status")).toHaveTextContent("On shelf");
  });

  it("renders nothing when delight is switched off", () => {
    delight.enabled = false;
    const { container } = render(<SpaceWorksDemo />);
    expect(container).toBeEmptyDOMElement();
  });
});
