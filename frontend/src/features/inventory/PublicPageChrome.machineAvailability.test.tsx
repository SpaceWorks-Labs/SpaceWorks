import { render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { TenantBootstrap } from "../../lib/api";
import { publicPageChrome } from "./PublicPageChrome";

vi.mock("../../lib/publicHome", () => ({ publicFamilies: () => [] }));

it("does not offer a legacy print or job link when job requests are off", () => {
  const bootstrap = { makerspace: { slug: "lab", name: "Lab" }, modules: ["machine_service", "membership", "presence"], features: [], branding: {} } as unknown as TenantBootstrap;
  const nav = publicPageChrome("lab", "Lab", path => `/m/lab/${path ?? ""}`, bootstrap).nav;
  expect(nav.some(item => /machine-jobs\/new|\/print$/.test(item.href))).toBe(false);
  const on = publicPageChrome("lab", "Lab", path => `/m/lab/${path ?? ""}`, { ...bootstrap, features: ["machines.job_requests"] }).nav;
  expect(on.some(item => item.href.endsWith("machine-jobs/new"))).toBe(true);
});

it.each([
  ["events", "Events", []],
  ["machines", "Machines", []],
  ["bookings", "Book a space", []],
  ["machine_service", "Request a job", ["machines.job_requests"]],
  ["shop", "Shop", ["shop.online"]],
  ["shop.online", "Shop", []],
])("%s off removes %s from public navigation", (gate, label, features) => {
  const modules = ["events", "machines", "bookings", "machine_service", "membership", "presence", "shop"];
  const switches = [...new Set([...features, "shop.online"])];
  const show = (on: boolean) => {
    const visible = (keys: string[]) => keys.filter(key => on || key !== gate);
    const bootstrap = { makerspace: { slug: "lab", name: "Lab" }, modules: visible(modules),
      features: visible(switches), branding: {} } as unknown as TenantBootstrap;
    const { nav } = publicPageChrome("lab", "Lab", part => `/m/lab/${part ?? ""}`, bootstrap);
    return <nav aria-label="Public sections">{nav.map(item => <a href={item.href} key={item.href}>{item.label}</a>)}</nav>;
  };
  const view = render(show(false));
  const nav = within(screen.getByRole("navigation", { name: "Public sections" }));
  expect(nav.getByRole("link", { name: "Home" })).toBeVisible();
  expect(nav.queryAllByRole("link", { name: label })).toHaveLength(0);
  view.rerender(show(true));
  expect(nav.getByRole("link", { name: label })).toBeVisible();
});
