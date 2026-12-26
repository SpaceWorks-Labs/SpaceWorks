import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SUPPORTED_LOCALES } from "../../generated/locales";
import { localeSource, setExplicitLocale } from "../../lib/i18n";
import { expectNoA11yViolations } from "../../test/axe";
import { ToastHost } from "../ui";
import { clearToasts } from "../ui/toastStore";
import { LanguageSwitcher } from "./LanguageSwitcher";

afterEach(() => { setExplicitLocale(null); clearToasts(); });

describe("LanguageSwitcher", () => {
  it("lists the registry: one English entry, checked, no dead option", async () => {
    render(<LanguageSwitcher />);
    const trigger = screen.getByRole("button", { name: "Language: English" });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    fireEvent.click(trigger);
    const items = screen.getAllByRole("menuitemradio");
    // One entry per registry locale (German joined the registry), only English checked, each in its own language.
    expect(items.map((item) => item.textContent)).toEqual(SUPPORTED_LOCALES.map((locale) => locale.code === "en" ? `${locale.label}✓` : locale.label));
    expect(items.map((item) => item.getAttribute("lang"))).toEqual(SUPPORTED_LOCALES.map((locale) => locale.code));
    expect(items.filter((item) => item.getAttribute("aria-checked") === "true")).toEqual([items[0]]);
    await waitFor(() => expect(items[0]).toHaveFocus());
    expect(items[0]).toHaveAttribute("aria-checked", "true");
    expect(items[0]).toHaveAttribute("lang", "en");
  });

  it("is keyboard operable and returns focus on Escape", () => {
    render(<LanguageSwitcher />);
    const trigger = screen.getByRole("button", { name: "Language: English" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(screen.getByRole("menu", { name: "Choose a language" })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it("stores an explicit choice and saves it to the account", async () => {
    const persist = vi.fn().mockResolvedValue(undefined);
    render(<LanguageSwitcher onPersist={persist} />);
    fireEvent.click(screen.getByRole("button", { name: "Language: English" }));
    fireEvent.click(screen.getByRole("menuitemradio", { name: /English/ }));
    await waitFor(() => expect(persist).toHaveBeenCalledWith("en"));
    await waitFor(() => expect(localeSource()).toBe("explicit"));
  });

  it("saves to the account before the switch, which reloads the page, and waits at most three seconds (screens-06 F16)", async () => {
    let saved!: () => void;
    render(<LanguageSwitcher variant="select" onPersist={() => new Promise<void>((resolve) => { saved = resolve; })} />);
    const field = screen.getByLabelText("Language");
    fireEvent.change(field, { target: { value: "de" } });
    expect(field).toHaveValue("de");
    expect(document.documentElement.lang).toBe("en");
    await act(async () => saved());
    // The switch waits for the language's texts, which are downloaded first (decision 2372).
    await waitFor(() => expect(document.documentElement.lang).toBe("de"), { timeout: 10_000 });

    vi.useFakeTimers();
    try {
      fireEvent.change(screen.getByRole("combobox"), { target: { value: "" } }); // "Use the space's default": the account gets null
      expect(localeSource()).toBe("explicit");
      await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
      expect(localeSource()).toBe("explicit"); // Not confirmed by the account, so nothing changes (screens-06-r2 F2).
    } finally { vi.useRealTimers(); }
  });

  it("reports a failed account save without losing the browser choice", async () => {
    render(<><LanguageSwitcher variant="select" onPersist={() => Promise.reject(new Error("x"))} /><ToastHost /></>);
    fireEvent.change(screen.getByLabelText("Language"), { target: { value: "en" } });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("could not be saved"));
    expect(localeSource()).toBe("explicit");
  });

  it("has no axe violations in either variant", async () => {
    const { container, unmount } = render(<LanguageSwitcher />);
    fireEvent.click(screen.getByRole("button", { name: "Language: English" }));
    await expectNoA11yViolations(container);
    unmount();
    const select = render(<LanguageSwitcher variant="select" />);
    await expectNoA11yViolations(select.container);
  });
});
