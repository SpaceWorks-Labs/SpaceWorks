import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { TenantBootstrap } from "../../lib/api";
import { ClosedNoticeBanner } from "../public/ClosedNoticeBanner";
import { MakerspacePublicSiteSettings } from "./MakerspacePublicSiteSettings";
import type { Makerspace } from "./panels/shared";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

it("hides the closed notice editor while public_site.closed_notice is off", async () => {
  staffRequest.mockResolvedValue({ public_closed_notice: "Workshop closed for maintenance", public_reopens_on: null });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const show = (enabled_features: string[]) => <QueryClientProvider client={client}>
    <MakerspacePublicSiteSettings makerspace={{ id: 7, enabled_features } as Makerspace} loading={false} />
  </QueryClientProvider>;
  const view = render(show([]));
  expect(screen.getByRole("checkbox", { name: "Publish public site" })).toBeVisible();
  expect(screen.queryAllByRole("group", { name: "Closed-for-now banner" })).toHaveLength(0);
  expect(staffRequest).not.toHaveBeenCalled();
  view.rerender(show(["public_site.closed_notice"]));
  expect(await screen.findByRole("group", { name: "Closed-for-now banner" })).toBeVisible();
});

it("shows the closed notice only when the public bootstrap publishes it", () => {
  const show = (on: boolean) => <ClosedNoticeBanner bootstrap={{ makerspace: on
    ? { closed_notice: { text: "Workshop closed for maintenance", reopens_on: null } } : {} } as TenantBootstrap} />;
  const view = render(show(false));
  expect(screen.queryAllByText("Workshop closed for maintenance")).toHaveLength(0);
  view.rerender(show(true));
  expect(screen.getByText("Workshop closed for maintenance")).toBeVisible();
});
