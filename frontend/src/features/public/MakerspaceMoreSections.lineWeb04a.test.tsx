/** line-web-04a P2-F9: the map link is not promised to be Google Maps; it matches the header's wording. */
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import type { TenantBootstrap } from "../../lib/api";
import { ContactSection } from "./MakerspaceMoreSections";

it("calls an OpenStreetMap link 'Get directions', not Google Maps", () => {
  const bootstrap = { makerspace: { location: "12 Mill Road", map_url: "https://www.openstreetmap.org/#map=18/52.2/0.13" },
    branding: {} } as unknown as TenantBootstrap;
  render(<MemoryRouter><ContactSection bootstrap={bootstrap} /></MemoryRouter>);
  expect(screen.getByRole("link", { name: "Get directions" })).toHaveAttribute("href", "https://www.openstreetmap.org/#map=18/52.2/0.13");
  expect(screen.queryByText(/Google Maps/)).toBeNull();
});
