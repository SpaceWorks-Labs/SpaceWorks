import { fireEvent, render, screen } from "@testing-library/react";
import { Circle } from "lucide-react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";
import { LanguageSwitcher } from "./LanguageSwitcher";

vi.mock("../../generated/locales", () => ({ SUPPORTED_LOCALES: [{ code: "en", label: "English" }, { code: "fr", label: "Français" }] }));
vi.mock("../../lib/i18n", async original => ({ ...await original<typeof import("../../lib/i18n")>(), setExplicitLocale: vi.fn() }));

it("scopes the More preference to an account even when display names match", () => {
  const entry = (key: string) => ({ key, label: key, href: "/" + key, icon: Circle });
  const nav = [{ key: "inventory", items: ["a", "b", "c", "d"].map(entry), more: [entry("e")] }];
  const show = (id: number) => <MemoryRouter><Sidebar variant="staff" nav={nav} activeKey="a" user={{ name: "Casey", id, menu: [] }} /></MemoryRouter>;
  localStorage.clear();
  const view = render(show(11));
  fireEvent.click(screen.getByRole("button", { name: /More/ }));
  expect(screen.getByRole("button", { name: /More/ })).toHaveAttribute("aria-expanded", "true");
  expect(localStorage.getItem("sidebar:account:11:inventory")).toBe("open");
  expect(Object.keys(localStorage).every(key => !key.includes("Casey"))).toBe(true);
  view.rerender(show(22));
  expect(screen.getByRole("button", { name: /More/ })).toHaveAttribute("aria-expanded", "false");
  localStorage.clear();
});

it("leaves keyboard focus on the chosen item through an unrelated rerender", () => {
  const view = render(<LanguageSwitcher />);
  fireEvent.click(screen.getByRole("button", { name: /Language/ }));
  const first = screen.getByRole("menuitemradio", { name: "English" });
  const second = screen.getByRole("menuitemradio", { name: "Français" });
  fireEvent.keyDown(first, { key: "ArrowDown" });
  expect(second).toHaveFocus();
  view.rerender(<LanguageSwitcher />);
  expect(second).toHaveFocus();
});

it("shows language preference persistence failures visibly", async () => {
  render(<LanguageSwitcher onPersist={vi.fn(async () => { throw new Error("Offline"); })} />);
  fireEvent.click(screen.getByRole("button", { name: /Language/ }));
  fireEvent.click(screen.getByRole("menuitemradio", { name: "Français" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Your language could not be saved to your account.");
  expect(alert).not.toHaveClass("sr-only");
});
