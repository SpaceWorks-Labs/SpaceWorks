import { fireEvent, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { useMakerspaceSettingsSections } from "./makerspaceSettingsSections";
import type { Makerspace } from "./StaffPanels";
import { renderStaffPanel } from "./staffPanelTestkit";

const space = (id: number) => ({ id, name: `Lab ${id}`, slug: `lab-${id}`, enabled_modules: ["staff_admin"],
  enabled_features: ["loans.enabled", "inventory.kiosk"] }) as unknown as Makerspace;
function Lending({ makerspace }: { makerspace: Makerspace }) {
  const sections = useMakerspaceSettingsSections({ makerspace, settings: makerspace, loading: false, isSuperadmin: false, canManageMakerspace: true });
  return <>{(sections.find((section) => section.id === "lending") as { rows: React.ReactNode }).rows}</>;
}

it("never shows one space's station PIN under another space (screens-01a-r2 F9)", async () => {
  staffRequest.mockImplementation((path: string, init?: RequestInit) => Promise.resolve(path.endsWith("/kiosk-stations/") && init?.method === "POST"
    ? { id: 9, name: "Desk", kind: "handover", enabled: true, public_token: "t", version: 1, station_url: "http://x/k/t", pin: "12345678" }
    : { count: 0, next: null, results: [] }));
  const view = renderStaffPanel(<Lending makerspace={space(4)} />);
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Create station" }));
  expect(await screen.findByText("12345678")).toBeVisible();
  view.rerenderPanel(<Lending makerspace={space(5)} />);
  expect(screen.getByLabelText("Name")).toHaveValue("");
  expect(screen.queryByText("12345678")).toBeNull();
});
