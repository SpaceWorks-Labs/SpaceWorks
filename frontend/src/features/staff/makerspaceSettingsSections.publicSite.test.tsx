import { screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn(() => new Promise(() => undefined)) }));

import { helpArticle } from "../help/helpContent";
import { useMakerspaceSettingsSections } from "./makerspaceSettingsSections";
import type { Makerspace } from "./StaffPanels";
import { renderStaffPanel } from "./staffPanelTestkit";

const space = { id: 4, name: "Lab", slug: "lab", enabled_modules: ["staff_admin"], enabled_features: [] } as unknown as Makerspace;
function Section({ id }: { id: string }) {
  const section = useMakerspaceSettingsSections({ makerspace: space, settings: space, loading: false, isSuperadmin: false, canManageMakerspace: true })
    .find(item => item.id === id) as { title: string; rows: React.ReactNode };
  return <><h2>{section.title}</h2>{section.rows}</>;
}

it("keeps the publish switch in the section its help article names (persona-fx-setup F8)", () => {
  const branding = renderStaffPanel(<Section id="branding" />);
  expect(screen.getByRole("checkbox", { name: "Publish public site" })).toBeVisible();
  const title = screen.getAllByRole("heading", { level: 2 })[0].textContent;
  expect(helpArticle("space-manager/public-site-and-branding")?.body).toContain(`Under **${title}**, tick **Publish public site**`);
  branding.unmount();
  renderStaffPanel(<Section id="general" />);
  expect(screen.queryByRole("checkbox", { name: "Publish public site" })).toBeNull();
});
