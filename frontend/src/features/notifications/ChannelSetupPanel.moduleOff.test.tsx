import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { channelSpecs, defaultChannel } from "./channelCatalog";
import { ChannelSetupPanel } from "./ChannelSetupPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

const specs = channelSpecs();
const modules = specs.flatMap(spec => spec.module ? [spec.module] : []);

it.each(specs.filter(spec => spec.module))("$module off hides the $label settings button", async spec => {
  // A retained configuration is still available to the settings read after uninstall.
  staffRequest.mockResolvedValue({ results: specs.map(defaultChannel) });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const show = (enabledModules: string[]) => <QueryClientProvider client={client}>
    <ChannelSetupPanel makerspaceId={5} enabledModules={enabledModules} />
  </QueryClientProvider>;
  const view = render(show(modules.filter(key => key !== spec.module)));
  const list = within(await screen.findByRole("list", { name: "Notification channels" }));
  const name = new RegExp(`^${spec.label}`);
  expect(list.queryAllByRole("button", { name })).toHaveLength(0);
  view.rerender(show(modules));
  expect(list.getByRole("button", { name })).toBeVisible();
});
