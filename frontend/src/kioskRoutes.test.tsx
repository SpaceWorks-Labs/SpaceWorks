import { render, screen } from "@testing-library/react";
import { MemoryRouter, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { kioskRoutes } from "./kioskRoutes";

vi.mock("./features/kiosk/PublicDeskKioskPage", () => ({ PublicDeskKioskPage: ({ slug }: { slug?: string }) => <p>desk:{slug}</p> }));
vi.mock("./AppRoutesLazyPages", async () => {
  const { useParams } = await import("react-router-dom");
  return { KioskStationPage: ({ token }: { token?: string }) => <p>station:{token ?? useParams().stationToken}</p> };
});

const UUID = "123e4567-e89b-12d3-a456-426614174000";
const at = (path: string) => render(<MemoryRouter initialEntries={[path]}><Routes>{kioskRoutes()}</Routes></MemoryRouter>);

// UI-FIX-ROLES M7: single and central mode spread this one fragment, so both resolve the same kiosk URLs.
describe("kioskRoutes (shared by the single and central route tables)", () => {
  it("opens a station for /kiosk/<uuid>", () => {
    at(`/kiosk/${UUID}`);
    expect(screen.getByText(`station:${UUID}`)).toBeInTheDocument();
  });

  it("opens the desk for /kiosk/<makerspace slug>", () => {
    at("/kiosk/riverside");
    expect(screen.getByText("desk:riverside")).toBeInTheDocument();
  });

  it("opens a station under /m/<slug>/kiosk/<token>", () => {
    at(`/m/riverside/kiosk/${UUID}`);
    expect(screen.getByText(`station:${UUID}`)).toBeInTheDocument();
  });
});
