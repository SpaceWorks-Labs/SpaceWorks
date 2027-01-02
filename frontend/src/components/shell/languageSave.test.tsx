import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { localeSource, setExplicitLocale } from "../../lib/i18n";
import { LeaveGuard } from "../../lib/LeaveGuard";
import { registerUnsavedWork } from "../../lib/unsavedWork";
import { ToastHost } from "../ui/ToastHost";
import { clearToasts } from "../ui/toastStore";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

const lang = () => document.documentElement.lang;
const notices = () => within(screen.getByRole("complementary", { name: "Notifications" }));
const choose = (value: string) => fireEvent.change(screen.getByLabelText("Language"), { target: { value } });
/** The page after the reload: a new shell with the same account, its menu closed. */
const nextPage = (saveLanguage: (code: string | null) => Promise<unknown>) =>
  render(<MemoryRouter><UserMenu user={{ name: "Asha", menu: [], saveLanguage }} /><ToastHost /></MemoryRouter>);

// The German texts take seconds to load here the first time; the tests are about saving, not about that download.
beforeAll(async () => { await import("../../locales/de/messages.po"); }, 60_000);
beforeEach(() => { sessionStorage.clear(); clearToasts(); });
afterEach(() => { vi.useRealTimers(); setExplicitLocale(null); });

it("tells a refused save after the page reloaded, once, with a way to try again", async () => {
  const save = vi.fn().mockRejectedValueOnce(new Error("refused")).mockResolvedValue({});
  const page = render(<LanguageSwitcher variant="select" onPersist={save} />);
  choose("de");
  await waitFor(() => expect(lang()).toBe("de"));
  page.unmount();
  setExplicitLocale("en"); // Only to read this test's page in English.

  const after = nextPage(save);
  expect(notices().getByText(/could not be saved to your account\. It still applies in this browser/)).toBeVisible();
  fireEvent.click(notices().getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(save.mock.calls).toEqual([["de"], ["de"]]));
  await waitFor(() => expect(screen.getAllByText("Deine Sprache ist in deinem Konto gespeichert.").length).toBeGreaterThan(0));
  expect(lang()).toBe("de"); // The confirmation is in the language that was just saved.
  expect(screen.queryByText(/could not be saved/)).toBeNull();
  expect(screen.queryByText("Deine Sprache konnte nicht in deinem Konto gespeichert werden. Sie gilt trotzdem weiter in diesem Browser.")).toBeNull();
  after.unmount();
  clearToasts();
  setExplicitLocale("en");
  nextPage(save);
  expect(notices().queryByRole("button")).toBeNull();
});

it("tells a save that took longer than three seconds", async () => {
  vi.useFakeTimers();
  const page = render(<LanguageSwitcher variant="select" onPersist={() => new Promise(() => undefined)} />);
  choose("de");
  expect(screen.getByRole("status")).toHaveTextContent("Saving…");
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(lang()).toBe("de");
  page.unmount();
  setExplicitLocale("en");
  nextPage(async () => ({}));
  expect(notices().getByText(/took too long, so emails may still use your old language/)).toBeVisible();
});

it("two quick choices end in the last one, which is also saved last", async () => {
  const waiting: (() => void)[] = [];
  const save = vi.fn((_code: string | null) => new Promise<void>((resolve) => { waiting.push(resolve); }));
  const seen: string[] = [];
  const watch = new MutationObserver(() => seen.push(lang()));
  watch.observe(document.documentElement, { attributeFilter: ["lang"] });
  render(<LanguageSwitcher variant="select" onPersist={save} />);
  choose("de");
  choose("en");
  expect(save.mock.calls).toEqual([["de"]]);
  await act(async () => waiting[0]());
  expect(save.mock.calls).toEqual([["de"], ["en"]]);
  await act(async () => waiting[1]());
  watch.disconnect();
  expect(seen).not.toContain("de"); // Applying German would have reloaded the page.
  expect(lang()).toBe("en");
  expect(screen.getByLabelText("Language")).toHaveValue("en");
});

it("keeps the language when the space's default is refused, and does not say that it applies", async () => {
  setExplicitLocale("en");
  render(<><LanguageSwitcher variant="select" onPersist={() => Promise.reject(new Error("refused"))} /><ToastHost /></>);
  choose("");
  await waitFor(() => expect(notices().getByText("The space's default could not be saved to your account, so your language stays as it is.")).toBeVisible());
  expect(localeSource()).toBe("explicit");
  expect(screen.getByLabelText("Language")).toHaveValue("en");
});

it.each([["refused", true], ["saved", false]])("text typed while the choice is %s: \"Keep editing\" keeps no note and the next load has the new language (screens-06-r3 F5)", async (_name, refused) => {
  setExplicitLocale("en");
  let answer = () => {};
  const save = vi.fn(() => new Promise<void>((resolve, reject) => { answer = () => refused ? reject(new Error("refused")) : resolve(); }));
  const router = createMemoryRouter([{ path: "/", element: <><LanguageSwitcher variant="select" onPersist={save} /><ToastHost /><LeaveGuard /></> }]);
  render(<RouterProvider router={router} />);
  choose("de");
  const done = registerUnsavedWork(null); // Typed during the save.
  await act(async () => answer());
  fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
  expect(lang()).toBe("en");
  expect(sessionStorage.length).toBe(0);
  expect(notices().getByText("Your new language applies the next time this page loads.")).toBeVisible();
  expect(Boolean(notices().queryByText(/could not be saved to your account/))).toBe(refused);
  expect(Object.values({ ...localStorage })).toContain("de");
  done();
});

it("keeps the language and the typed text guarded when the new texts cannot be loaded", async () => {
  vi.resetModules();
  vi.doMock("../../locales/de/messages.po", () => { throw new TypeError("Failed to fetch dynamically imported module"); });
  const { applyLanguage, savingLanguage } = await import("./languageSave");
  const { toastStore } = await import("../ui/toastStore");
  const applying = applyLanguage("de");
  expect(savingLanguage()).toEqual({ code: "de" }); // The switcher shows the choice and "Saving" meanwhile.
  expect(await applying).toBe(false);
  expect(savingLanguage()).toBeNull();
  expect(lang()).toBe("en");
  expect(toastStore.snapshot().map((toast) => toast.message).join()).toMatch(/could not be loaded, so your language stays/);
  vi.doUnmock("../../locales/de/messages.po");
});
