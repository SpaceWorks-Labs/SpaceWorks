import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { DayPassProductsSettings } from "./DayPassProductsSettings";
import { GuestPassPolicySettings } from "./GuestPassPolicySettings";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const { language } = vi.hoisted(() => ({ language: { value: "en-US" } }));
vi.mock("../../../lib/format", async (original) => ({ ...(await original<typeof import("../../../lib/format")>()), formatLocale: () => language.value }));

const policy = {
  guest_borrowing_mode: "none", guest_machine_mode: "none", sponsored_liability: "guest", walk_in_registration_creates: "guest_pass",
  waiver_required_on_site: true, waiver_gate_without_passes: false, sponsor_min_tenure_days: 0, max_concurrent_guests_per_sponsor: 2, sponsor_must_be_present: false,
  visits_before_join_prompt: 3, hard_visit_cap: null, day_pass_daily_cap: null,
};
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

describe("GuestPassPolicySettings", () => {
  beforeEach(() => {
    vi.mocked(staffRequest).mockReset();
    vi.mocked(staffRequest).mockImplementation(async (_path: string, options?: RequestInit) => options?.method === "PATCH" ? { ...policy, ...JSON.parse(options.body as string) } : policy);
  });

  it("saves the changed borrowing mode and visit cap", async () => {
    wrap(<GuestPassPolicySettings makerspaceId={3} />);
    const borrowing = await screen.findByRole("combobox", { name: "Guest borrowing" });
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    fireEvent.change(borrowing, { target: { value: "full_with_deposit" } });
    fireEvent.change(screen.getByLabelText("Visit limit"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/guest-pass-policy", expect.objectContaining({ method: "PATCH" })));
    const body = JSON.parse(vi.mocked(staffRequest).mock.calls.find(([, options]) => options?.method === "PATCH")![1]!.body as string);
    expect(body).toEqual({ guest_borrowing_mode: "full_with_deposit", hard_visit_cap: 5 });
  });

  it("leaves the waiver switches to the Visitor waiver section (EV-25)", async () => {
    wrap(<GuestPassPolicySettings makerspaceId={3} />);
    fireEvent.change(await screen.findByRole("combobox", { name: "Guest borrowing" }), { target: { value: "full_with_deposit" } });
    expect(screen.queryByRole("switch", { name: "Require the waiver" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/guest-pass-policy", expect.objectContaining({ method: "PATCH" })));
    const body = JSON.parse(vi.mocked(staffRequest).mock.calls.find(([, options]) => options?.method === "PATCH")![1]!.body as string);
    expect(body).not.toHaveProperty("waiver_required_on_site");
    expect(body).not.toHaveProperty("waiver_gate_without_passes");
  });

  it("r4 F4: an emptied count or unreadable visit limit is refused at the box, never saved as 0 or no limit", async () => {
    wrap(<GuestPassPolicySettings makerspaceId={3} />);
    await screen.findByRole("combobox", { name: "Guest borrowing" });
    const guests = screen.getByLabelText("Guests per member at once");
    fireEvent.change(guests, { target: { value: "" } });
    expect(guests).toHaveAccessibleDescription(/Enter a number\. Use 0 for none\./);
    const limit = screen.getByLabelText("Visit limit");
    fireEvent.change(limit, { target: { value: "5" } });
    Object.defineProperty(limit, "validity", { configurable: true, value: { badInput: true } });
    fireEvent.change(limit, { target: { value: "" } });
    expect(limit).toHaveAccessibleDescription(/Enter a whole number of 0 or more\./);
    fireEvent.submit(limit.closest("form")!);
    expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "PATCH")).toEqual([]);
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    fireEvent.change(guests, { target: { value: "0" } });
    Object.defineProperty(limit, "validity", { configurable: true, value: { badInput: false } });
    fireEvent.change(limit, { target: { value: "7" } });
    fireEvent.change(limit, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(true));
    const body = JSON.parse(vi.mocked(staffRequest).mock.calls.find(([, options]) => options?.method === "PATCH")![1]!.body as string);
    // The visit limit is empty again, as it is stored: nothing to send for it (screens-04-r3 F2).
    expect(body).toEqual({ max_concurrent_guests_per_sponsor: 0 });
  });

  it("shows a load error", async () => {
    vi.mocked(staffRequest).mockRejectedValue(new Error("Policy unavailable"));
    wrap(<GuestPassPolicySettings makerspaceId={3} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Policy unavailable");
  });
});

describe("DayPassProductsSettings", () => {
  const product = { id: 4, name: "Weekend pass", amount: "12.50", currency: "EUR", entitlements: { borrow: "none" }, daily_cap: 10, is_public: true, is_active: true, archived_at: null };
  beforeEach(() => {
    vi.mocked(staffRequest).mockReset();
    vi.mocked(staffRequest).mockImplementation(async (path: string, options?: RequestInit) => options?.method ? product : path.endsWith("day-pass-products") ? [product] : []);
  });

  it("lists, creates and archives day passes", async () => {
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    expect(await screen.findByText("Weekend pass")).toBeVisible();
    expect(screen.getByText(/10 per day/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Archive" }));
    const archive = await screen.findByRole("dialog", { name: "Weekend pass" });
    fireEvent.click(within(archive).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/day-pass-products/4/archive", { method: "POST", body: "{}" }));
    await waitFor(() => expect(archive).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Add a day pass" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Open day" } });
    fireEvent.change(within(dialog).getByLabelText(/Price/), { target: { value: "0" } });
    fireEvent.change(within(dialog).getByLabelText("Machine use on this pass"), { target: { value: "supervised" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/day-pass-products", expect.objectContaining({ method: "POST" })));
    const body = JSON.parse(vi.mocked(staffRequest).mock.calls.find(([path, options]) => String(path).endsWith("day-pass-products") && options?.method === "POST")![1]!.body as string);
    expect(body).toMatchObject({ name: "Open day", amount: "0", currency: "", daily_cap: null, entitlements: { machines: "supervised" } });
  });

  it("r4 F1: a comma price is 12.50, never 1250; an emptied price is refused; 0 is a free pass", async () => {
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    const price = within(dialog).getByLabelText(/Price/);
    const posted = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "PATCH").map(([, options]) => JSON.parse(String(options!.body)));
    fireEvent.change(price, { target: { value: "" } });
    expect(within(dialog).getByText("Enter a price. Use 0 for a free pass.")).toBeVisible();
    fireEvent.submit(dialog.querySelector("form")!);
    expect(posted()).toEqual([]);
    fireEvent.change(price, { target: { value: "12,50" } });
    expect(price).toHaveValue("12,50");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(posted()).toHaveLength(1));
    expect(posted()[0].amount).toBe("12.50");
  });

  it("r4 F1: a typed 0 is sent as a free pass", async () => {
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Price/), { target: { value: "0" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/day-pass-products/4", expect.objectContaining({ method: "PATCH" })));
    const sent = vi.mocked(staffRequest).mock.calls.find(([, options]) => options?.method === "PATCH")![1]!;
    expect(JSON.parse(String(sent.body)).amount).toBe("0");
  });
});

describe("DayPassProductsSettings: the price in its real currency (line-web-04b r5)", () => {
  const usd = { id: 5, name: "Day", amount: "12.50", currency: "USD", entitlements: {}, daily_cap: null, is_public: true, is_active: true, archived_at: null };
  const serve = (spaceCurrency: string, rows: object[]) => {
    language.value = "en-US";
    vi.mocked(staffRequest).mockReset();
    vi.mocked(staffRequest).mockImplementation(async (path: string, options?: RequestInit) => options?.method ? { ...usd, ...JSON.parse(String(options.body)) }
      : path.endsWith("/profile") ? { default_currency: spaceCurrency } : path.endsWith("day-pass-products") ? rows : []);
  };
  const sent = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "POST" || options?.method === "PATCH")
    .map(([, options]) => JSON.parse(String(options!.body)));
  const profileRead = () => waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/3/profile"));

  it("F4: a blank currency is the space's own: 1.250 is a dinar price in a dinar space with no passes yet", async () => {
    serve("kwd", []);
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    await profileRead();
    fireEvent.click(await screen.findByRole("button", { name: "Add a day pass" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Day" } });
    fireEvent.change(within(dialog).getByLabelText(/Price/), { target: { value: "1.250" } });
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Save day pass" })).toBeEnabled());
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toMatchObject({ amount: "1.250", currency: "" });
  });

  it("F4: a dollar pass moved to yen with the price untouched is refused, never sent as 12.50 yen", async () => {
    serve("usd", [usd]);
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    await profileRead();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Currency/), { target: { value: "JPY" } });
    expect(within(dialog).getByRole("button", { name: "Save day pass" })).toBeDisabled();
    fireEvent.submit(dialog.querySelector("form")!);
    expect(sent()).toEqual([]);
    fireEvent.change(within(dialog).getByLabelText(/Price/), { target: { value: "1250" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toMatchObject({ amount: "1250", currency: "JPY" });
  });

  it("F3: in German a stored 1.255 dinar price shows as 1,255 and saves unchanged", async () => {
    serve("kwd", [{ ...usd, amount: "1.255", currency: "" }]);
    language.value = "de-DE";
    wrap(<DayPassProductsSettings makerspaceId={3} />);
    const edit = await screen.findByRole("button", { name: "Edit" });
    await waitFor(() => expect(edit).toBeEnabled());
    fireEvent.click(edit);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText(/Price/)).toHaveValue("1,255");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save day pass" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0].amount).toBe("1.255");
    language.value = "en-US";
  });
});
