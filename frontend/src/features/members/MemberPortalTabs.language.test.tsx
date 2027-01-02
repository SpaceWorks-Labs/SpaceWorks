import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { setExplicitLocale } from "../../lib/i18n";
import { MemberPortalTabs } from "./MemberPortalTabs";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: vi.fn() }));
beforeEach(() => vi.mocked(memberRequest).mockReset().mockResolvedValue({}));
afterEach(() => setExplicitLocale(null));

const chooseGerman = (signedIn: boolean) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/member"]}>
    <MemberPortalTabs modules={[]} active="overview" user={{ name: "Asha", menu: [], ...(signedIn ? { onSignOut: () => undefined } : {}) }}><p>content</p></MemberPortalTabs>
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getAllByRole("button", { name: /Asha/ })[0]);
  fireEvent.change(screen.getAllByLabelText("Language")[0], { target: { value: "de" } });
};
const saves = () => vi.mocked(memberRequest).mock.calls.filter(([path]) => path === "/auth/me");

it("a language chosen in the user menu is saved to the signed-in account (screens-06 F16)", async () => {
  chooseGerman(true);
  await waitFor(() => expect(saves()).toHaveLength(1));
  expect(saves()[0][1]).toMatchObject({ method: "PATCH", keepalive: true, body: JSON.stringify({ preferred_locale: "de" }) });
});
it("a signed-out visitor only changes this browser", async () => {
  chooseGerman(false);
  await waitFor(() => expect(document.documentElement.lang).toBe("de"), { timeout: 10_000 });
  expect(saves()).toHaveLength(0);
});
