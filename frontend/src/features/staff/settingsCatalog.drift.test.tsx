import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Makerspace } from "./panels/shared";
import { useMakerspaceSettingsSections } from "./makerspaceSettingsSections";
import { SECTION_GATES, settingAllowed } from "./settingsCatalogAccess";
import { hubEntries } from "./settingsHubCatalog";
import { orderedSettingsSections, settingsGroups } from "./settingsSections";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn(() => new Promise(() => {})),
  publicV1Request: vi.fn(() => new Promise(() => {})) }));

// Decision 1093: the staff-wide search gates Settings sections without rendering the page, so its gates
// must say exactly what the page builds. This renders the page's own section builder for several spaces
// and fails the moment a section is added, renamed or re-gated on one side only.
const SPACES: Record<string, { enabled_modules: string[]; enabled_features: string[] }> = {
  nothing: { enabled_modules: [], enabled_features: [] },
  everything: { enabled_modules: ["membership", "presence", "bookings", "events", "machines", "machine_service", "email", "notifications", "request_workflow"],
    enabled_features: ["loans.enabled", "inventory.kiosk", "presence.public_display", "membership.guest_passes", "membership.minors",
      "membership.wallet_passes", "cards.photo_cutout", "charges.pricing"] },
  membershipOnly: { enabled_modules: ["membership"], enabled_features: ["membership.volunteer_credit"] },
  presenceOnly: { enabled_modules: ["presence"], enabled_features: [] },
  machineService: { enabled_modules: ["machine_service"], enabled_features: ["events.wallet_passes"] },
};

function builtSections(space: (typeof SPACES)[string]) {
  const makerspace = { id: 4, name: "Lab", slug: "lab", ...space } as unknown as Makerspace;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useMakerspaceSettingsSections({ makerspace, settings: makerspace, loading: false,
    isSuperadmin: false, canManageMakerspace: true }), { wrapper });
  return result.current.map(section => section.id).sort();
}

describe("settings catalog gates match the Settings page (decision 1093)", () => {
  it.each(Object.keys(SPACES))("builds exactly the gated sections for a space with %s on", name => {
    const space = SPACES[name];
    const actor = { actions: ["manage_makerspace"], isSuperadmin: false, allowedTabs: ["settings"], space };
    const gated = Object.keys(SECTION_GATES).filter(id => settingAllowed(SECTION_GATES[id], actor)).sort();
    expect(gated).toEqual(builtSections(space));
  });

  it("puts every section the page can build in the nav and in the search catalog", () => {
    const built = builtSections(SPACES.everything);
    const grouped = settingsGroups().flatMap(group => group.items);
    for (const id of built) expect(grouped, `${id} is missing from the settings nav`).toContain(id);
    expect(orderedSettingsSections(built).sort()).toEqual(built);
    const searchable = hubEntries(built, []).map(entry => entry.id);
    for (const id of built) expect(searchable, `${id} is missing from settings search`).toContain(id);
  });

  it("refuses every section to an actor without manage_makerspace", () => {
    const actor = { actions: ["edit_inventory", "view_inventory"], isSuperadmin: false, allowedTabs: ["settings", "inventory"], space: SPACES.everything };
    expect(Object.values(SECTION_GATES).some(gate => settingAllowed(gate, actor))).toBe(false);
  });
});
