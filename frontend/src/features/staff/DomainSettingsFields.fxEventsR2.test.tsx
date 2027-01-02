import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { DomainSettingsFields } from "./DomainSettingsFields";
import type { DomainSettingValues } from "./domainSettingsApi";
import { persistSelectedMakerspace } from "./staffTabs";

afterEach(() => { persistSelectedMakerspace(null); });

function mount(stored: DomainSettingValues["event_default_registration_audience"], modules: string[]) {
  const client = new QueryClient();
  client.setQueryData(["staff", "makerspaces"], [{ id: 7, enabled_modules: modules }]);
  persistSelectedMakerspace(7);
  render(<QueryClientProvider client={client}>
    <DomainSettingsFields values={{ event_default_registration_audience: stored }} disabled={false} pending={false}
      onSave={vi.fn()} />
  </QueryClientProvider>);
  const select = screen.getByRole("combobox", { name: "Default registration audience" });
  return within(select).queryByRole("option", { name: "Our members" });
}

// persona-fx-events-r2 F5 (decision 2150): "Members" as the space default needs the membership module.
it("does not offer Members as the default while membership is off", () => {
  expect(mount("accounts", ["events"])).toBeNull();
});

it("offers Members while membership is on", () => {
  const option = mount("accounts", ["events", "membership"]);
  expect(option).not.toBeNull();
  expect(option).not.toBeDisabled();
});

it("keeps a stored Members default visible but not choosable while membership is off", () => {
  const option = mount("members", ["events"]);
  expect(option).not.toBeNull();
  expect(option).toBeDisabled();
});
