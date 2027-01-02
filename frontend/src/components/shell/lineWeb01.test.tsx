import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Circle } from "lucide-react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";
import { setExplicitLocale } from "../../lib/i18n";
import { ToastHost } from "../ui/ToastHost";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

vi.mock("../../generated/locales", () => ({ SUPPORTED_LOCALES: [{ code: "en", label: "English" }, { code: "fr", label: "Français" }] }));
vi.mock("../../lib/i18n", async original => ({ ...await original<typeof import("../../lib/i18n")>(), setExplicitLocale: vi.fn(), canonicalLocale: (code: unknown) => code }));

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
  const onPersist = vi.fn(async () => { throw new Error("Offline"); });
  const page = render(<LanguageSwitcher onPersist={onPersist} />);
  fireEvent.click(screen.getByRole("button", { name: /Language/ }));
  fireEvent.click(screen.getByRole("menuitemradio", { name: "Français" }));
  await waitFor(() => expect(setExplicitLocale).toHaveBeenCalledWith("fr"));
  // Another language reloads the page, so the message is told by the page that comes after.
  page.unmount();
  render(<MemoryRouter><UserMenu user={{ name: "Casey", menu: [], saveLanguage: onPersist }} /><ToastHost /></MemoryRouter>);
  const message = within(await screen.findByRole("complementary", { name: "Notifications" })).getByText(/could not be saved to your account/);
  expect(message).toBeVisible();
});
