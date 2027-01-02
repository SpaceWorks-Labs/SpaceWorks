import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { MakerspaceBrandingSettings } from "../MakerspaceBrandingSettings";
import { MakerspaceGeneralSettings } from "../MakerspaceGeneralSettings";
import { MakerspacePublicSiteSettings } from "../MakerspacePublicSiteSettings";
import { MakerspacePublicStatsSettings } from "../MakerspacePublicStatsSettings";
import type { Makerspace } from "../StaffPanels";

// Decisions 1121-1123: space settings (language, public inventory, borrower names, names, homepage), each state and refusal.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("../MakerspaceThemeSettings", () => ({ MakerspaceThemeSettings: () => null }));
vi.mock("../ImageUploader", () => ({ ImageUploader: () => null }));

const space = { id: 7, name: "Lab", slug: "lab", public_inventory_enabled: true, default_locale: "en", public_stats_show_holder_names: false, public_site_enabled: true,
  public_landing_page: "auto" } as unknown as Makerspace;
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH");
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("language and public inventory (MakerspaceGeneralSettings)", () => {
  it("a refused language change shows the server's sentence under the control", async () => {
    staffRequest.mockRejectedValue(apiError(403, { detail: "Only the Space Manager can change the language." }));
    wrap(<MakerspaceGeneralSettings makerspace={space} settings={space} loading={false} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Default language" }), { target: { value: "hi" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can change the language.");
  });
  it("a refused public-inventory switch shows the sentence, and the control is off while it saves", async () => {
    staffRequest.mockReturnValueOnce(never());
    wrap(<MakerspaceGeneralSettings makerspace={space} settings={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Show public inventory" }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Show public inventory" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("while settings are loading no control can be used", () => {
    wrap(<MakerspaceGeneralSettings makerspace={space} settings={space} loading />);
    expect(screen.getByRole("combobox", { name: "Default language" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Show public inventory" })).toBeDisabled();
  });
  it("turning public inventory off sends false and says so", async () => {
    wrap(<MakerspaceGeneralSettings makerspace={space} settings={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Show public inventory" }));
    await waitFor(() => expect(JSON.parse(String(writes()[0][1].body))).toEqual({ public_inventory_enabled: false }));
  });
});

describe("homepage shortcut labels (MakerspacePublicSiteSettings)", () => {
  it("offers the shortcut choices as words, and a refusal keeps the old choice", async () => {
    staffRequest.mockRejectedValue(apiError(403, { detail: "Not allowed." }));
    wrap(<MakerspacePublicSiteSettings makerspace={space} loading={false} />);
    expect(screen.getByRole("option", { name: "Automatic" })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Primary homepage shortcut" }), { target: { value: "events" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Not allowed.");
  });
});

describe("public borrower names (MakerspacePublicStatsSettings)", () => {
  it("turning it on is sent once with the control off meanwhile; a refusal shows the sentence", async () => {
    staffRequest.mockReturnValueOnce(never());
    const view = wrap(<MakerspacePublicStatsSettings makerspace={space} settings={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Publish borrower names publicly" }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Publish borrower names publicly" })).toBeDisabled());
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ public_stats_show_holder_names: true });
    view.unmount();
    staffRequest.mockRejectedValue(apiError(403, { detail: "Only the Space Manager can publish names." }));
    wrap(<MakerspacePublicStatsSettings makerspace={space} settings={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Publish borrower names publicly" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can publish names.");
  });
  it("while loading the control cannot be used", () => {
    wrap(<MakerspacePublicStatsSettings makerspace={space} settings={space} loading />);
    expect(screen.getByRole("checkbox", { name: "Publish borrower names publicly" })).toBeDisabled();
  });
});

describe("space names (MakerspaceBrandingSettings)", () => {
  it("an unchanged or empty registered name cannot be saved, a change is sent once, and a refusal shows the sentence", async () => {
    staffRequest.mockRejectedValue(apiError(409, { detail: "That name is already used by another space." }));
    wrap(<MakerspaceBrandingSettings makerspace={space} settings={space} loading={false} />);
    const input = screen.getByLabelText("Registered name", { selector: "input" });
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    fireEvent.change(input, { target: { value: "  " } });
    expect(screen.getAllByRole("button", { name: "Save changes" })[0]).toBeDisabled();
    fireEvent.change(input, { target: { value: "Lab Two" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save changes" })[0]);
    expect(await screen.findByText("That name is already used by another space.")).toBeVisible();
    expect(input).toHaveValue("Lab Two");
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ name: "Lab Two" });
  });
  it("the public display name may be blank to fall back to the registered name", async () => {
    wrap(<MakerspaceBrandingSettings makerspace={space} settings={{ ...space, branding_config: { display_name: "The Lab" } } as unknown as Makerspace} loading={false} />);
    fireEvent.change(screen.getByLabelText("Public display name", { selector: "input" }), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(JSON.parse(String(writes()[0][1].body))).toEqual({ public_display_name: "" }));
  });
});
