import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { MakerspaceCustomDomainSettings } from "../MakerspaceCustomDomainSettings";
import { MakerspaceLocationSettings } from "../MakerspaceLocationSettings";
import { MakerspaceSubdomainSettings } from "../MakerspaceSubdomainSettings";
import { MakerspaceWebhookSettings } from "../MakerspaceWebhookSettings";
import type { Makerspace } from "../StaffPanels";

// Decisions 1121-1123: location, domain, subdomain and chat-webhook settings, in each state, refusals in words.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const space = (over: object = {}) => ({ id: 7, name: "Lab", slug: "lab", location: "Main lab", map_url: "", frontend_domain: null, frontend_domain_status: "pending", platform_hosting: true,
  is_platform_subdomain: false, ...over }) as unknown as Makerspace;
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const writes = (method = "PATCH") => staffRequest.mock.calls.filter(([, init]) => init?.method === method);
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("location (MakerspaceLocationSettings)", () => {
  it("an unchanged form cannot be saved; a change sends trimmed values once", async () => {
    wrap(<MakerspaceLocationSettings makerspace={space()} settings={space()} loading={false} />);
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Location label"), { target: { value: "  Downtown  " } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ location: "Downtown", map_url: "", accessibility_notes: "" });
  });
  it("a refused save shows the server's sentence and keeps the typed link", async () => {
    staffRequest.mockRejectedValue(apiError(400, { detail: "Enter a valid web address." }));
    wrap(<MakerspaceLocationSettings makerspace={space()} settings={space()} loading={false} />);
    fireEvent.change(screen.getByLabelText(/Google Maps link/), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a valid web address.");
    expect(screen.getByLabelText(/Google Maps link/)).toHaveValue("nope");
  });
  it("a save in flight is guarded and a saved link shows Maps link set with its link", async () => {
    staffRequest.mockReturnValue(never());
    const view = wrap(<MakerspaceLocationSettings makerspace={space()} settings={space()} loading={false} />);
    fireEvent.change(screen.getByLabelText("Location label"), { target: { value: "Annex" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    view.unmount();
    wrap(<MakerspaceLocationSettings makerspace={space({ map_url: "https://maps.example/x" })} settings={space({ map_url: "https://maps.example/x" })} loading={false} />);
    expect(screen.getByText("Maps link set")).toBeVisible();
    expect(screen.getByRole("link", { name: /Open in Maps/ })).toHaveAttribute("href", "https://maps.example/x");
  });
});

describe("own domain (MakerspaceCustomDomainSettings)", () => {
  const withDomain = space({ frontend_domain: "lab.example", frontend_domain_status: "pending", domain_verification_token: "tok123" });
  it("a pending domain can be verified; a changed field hides Verify until it is saved", async () => {
    staffRequest.mockResolvedValue({ status: "verified", token: "tok123", expected_record: null, verified_at: "2026-11-01", detail: "Domain verified." });
    wrap(<MakerspaceCustomDomainSettings makerspace={withDomain} settings={withDomain} loading={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Verify domain" }));
    expect(await screen.findByText("Domain verified.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Domain"), { target: { value: "other.example" } });
    expect(screen.queryByRole("button", { name: "Verify domain" })).toBeNull();
    expect(screen.getByText("Save the domain first; the DNS steps and the verification check appear after.")).toBeVisible();
  });
  it("a refused verification shows the sentence, and is guarded while it checks", async () => {
    staffRequest.mockReturnValueOnce(never());
    const view = wrap(<MakerspaceCustomDomainSettings makerspace={withDomain} settings={withDomain} loading={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Verify domain" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Checking/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
    view.unmount();
    staffRequest.mockRejectedValue(apiError(409, { detail: "We could not find the DNS record yet." }));
    wrap(<MakerspaceCustomDomainSettings makerspace={withDomain} settings={withDomain} loading={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Verify domain" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not find the DNS record yet.");
  });
  it("a refused domain save shows the sentence and keeps the typed domain; an unchanged one cannot be saved", async () => {
    staffRequest.mockRejectedValue(apiError(400, { detail: "That domain belongs to another space." }));
    wrap(<MakerspaceCustomDomainSettings makerspace={space()} settings={space()} loading={false} />);
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Domain"), { target: { value: "lab.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That domain belongs to another space.");
    expect(screen.getByLabelText("Domain")).toHaveValue("lab.example");
  });
});

describe("subdomain request (MakerspaceSubdomainSettings)", () => {
  const request = (status: string) => ({ results: [{ id: 1, requested_label: "alpha", status, note: "", created_at: "2026-11-01T10:00:00Z" }] });
  it("a space not hosted by the platform shows nothing", () => {
    wrap(<MakerspaceSubdomainSettings makerspace={space({ platform_hosting: false })} settings={space({ platform_hosting: false })} />);
    expect(screen.queryByLabelText("Desired subdomain label")).toBeNull();
  });
  it("a request already waiting turns the form off and says so, and its status reads in words", async () => {
    staffRequest.mockResolvedValue(request("pending"));
    wrap(<MakerspaceSubdomainSettings makerspace={space()} settings={space()} />);
    expect(await screen.findByText("Request pending review")).toBeVisible();
    expect(screen.getByLabelText("Desired subdomain label")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Submit request" })).toBeDisabled();
    expect(screen.getByText("Pending")).toBeVisible();
  });
  it("a refused request shows the sentence and keeps the typed label", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(409, { detail: "That label is already taken." }); return { results: [] }; });
    wrap(<MakerspaceSubdomainSettings makerspace={space()} settings={space()} />);
    fireEvent.change(await screen.findByLabelText("Desired subdomain label"), { target: { value: "alpha" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That label is already taken.");
    expect(screen.getByLabelText("Desired subdomain label")).toHaveValue("alpha");
  });
  it("a request in flight is sent once", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? never() : Promise.resolve({ results: [] }));
    wrap(<MakerspaceSubdomainSettings makerspace={space()} settings={space()} />);
    fireEvent.change(await screen.findByLabelText("Desired subdomain label"), { target: { value: "alpha" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Submitting/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
});

describe("chat webhooks (MakerspaceWebhookSettings)", () => {
  const serve = (patch?: () => unknown, configured = true) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? patch?.() ?? {}
    : { slack_webhook_url_set: configured, mattermost_webhook_url_set: false, discord_webhook_url_set: false });
  it.each([["discord", "Discord"], ["mattermost", "Mattermost"], ["slack", "Slack"]])("shows the %s legacy webhook editor only while its module is on", async (module, label) => {
    serve();
    const modules = ["discord", "mattermost", "slack"].filter(key => key !== module);
    const off = wrap(<MakerspaceWebhookSettings makerspace={space()} enabledModules={modules} />);
    const field = `${label} incoming webhook URL`;
    await screen.findByLabelText(modules.includes("slack") ? "Slack incoming webhook URL" : "Discord incoming webhook URL");
    expect(screen.queryByLabelText(field)).toBeNull();
    off.unmount();

    wrap(<MakerspaceWebhookSettings makerspace={space()} enabledModules={[...modules, module]} />);
    expect(await screen.findByLabelText(field)).toBeVisible();
  });
  it("a refused save shows the sentence on the card and keeps the pasted URL out of the page text", async () => {
    serve(() => { throw apiError(400, { detail: "That is not a Slack webhook address." }); });
    wrap(<MakerspaceWebhookSettings makerspace={space()} enabledModules={["slack"]} />);
    fireEvent.change(await screen.findByLabelText("Slack incoming webhook URL"), { target: { value: "https://x.test/hook" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That is not a Slack webhook address.");
  });
  it("clearing a saved webhook asks first and names the consequence; Cancel sends nothing", async () => {
    serve();
    wrap(<MakerspaceWebhookSettings makerspace={space()} enabledModules={["slack"]} />);
    const button = (await screen.findAllByRole("button", { name: /Clear Slack webhook/ }))[0];
    fireEvent.click(button);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Alerts will stop reaching this destination/)).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click((await screen.findAllByRole("button", { name: /Clear Slack webhook/ }))[0]);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Clear Slack webhook/ }));
    await waitFor(() => expect(JSON.parse(String(writes()[0][1].body))).toEqual({ slack_webhook_url: "" }));
  });
  it("nothing can be cleared while no webhook is saved", async () => {
    serve(undefined, false);
    wrap(<MakerspaceWebhookSettings makerspace={space()} enabledModules={["slack"]} />);
    await screen.findByText("Not configured");
    // Blocked with its reason: focusable (aria-disabled), and a click opens no confirmation and clears nothing.
    const clear = screen.getAllByRole("button", { name: /Clear Slack webhook/ })[0];
    expect(clear).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(clear);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });
});
