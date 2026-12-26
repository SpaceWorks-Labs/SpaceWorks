import { fireEvent, render as rtlRender, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
// Screens now read query-backed switches (help-centre bootstrap, #184 charge flags), so every render needs a client.
function render(ui: Parameters<typeof rtlRender>[0], options?: Parameters<typeof rtlRender>[1]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children?: Parameters<typeof rtlRender>[0] }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return rtlRender(ui, { wrapper, ...options });
}
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { announcerRegion } from "../../test/announcer";
import { expectNoA11yViolations } from "../../test/axe";
import { getAccessToken } from "../../lib/api";
import { NotMePage } from "./NotMePage";

const fetchMock = vi.fn();
const replace = vi.fn();
const json = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" } }));
// A new Response per call: the preview and the confirmation each read their own body.
const answers = (status: number, body: unknown) => fetchMock.mockImplementation(() => json(status, body));
const RESULT = { signed_out: true, password_reset_requested: true,
  mfa_reset: { superadmin: true, space_managers_of: [{ name: "Fab Lab", slug: "fab" }] } };

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", "/security/not-me#token=signed.alert.token");
});
afterEach(() => { vi.unstubAllGlobals(); document.head.querySelectorAll('meta[name="referrer"]').forEach(meta => meta.remove()); });

describe("NotMePage", () => {
  // Decision 2178: the result used to mount with its own status region, so screen readers never read it.
  it("reads the result through the region that was mounted before the click", async () => {
    answers(200, RESULT);
    render(<NotMePage />);
    const region = announcerRegion();
    expect(region).toBeEmptyDOMElement();
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    await waitFor(() => expect(region).toHaveTextContent("We signed you out on every device"));
    expect(region.isConnected).toBe(true);
  });

  it("clears the fragment, sets no-referrer and only asks for the list until the click", async () => {
    const { container } = render(<NotMePage />);
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/security/not-me");
    expect(document.head.querySelector('meta[name="referrer"]')).toHaveAttribute("content", "no-referrer");
    expect(screen.getByRole("heading", { level: 1, name: "Didn't do this?" })).toBeVisible();
    expect(screen.getByText("Older passkeys and authenticator apps stay as they are.")).toBeInTheDocument();
    await new Promise(resolve => setTimeout(resolve, 20));
    expect(fetchMock.mock.calls.map(([, init]) => JSON.parse(init.body))).toEqual([{ token: "signed.alert.token", preview: true }]);
    await expectNoA11yViolations(container);
  });

  it("posts the token cookie-less on click and names who can reset two-step sign-in", async () => {
    answers(200, RESULT);
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Your account is secured" })).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [url, init] = fetchMock.mock.calls[1];
    expect(String(url)).toMatch(/\/auth\/security-alerts\/not-me$/);
    expect(init).toMatchObject({ method: "POST", credentials: "omit", referrerPolicy: "no-referrer" });
    expect(JSON.parse(init.body)).toEqual({ token: "signed.alert.token" });
    expect(screen.getByText(/We emailed you a code to choose a new password/)).toBeInTheDocument();
    expect(screen.getByText(/ask the platform administrator or the Space Manager of Fab Lab/)).toBeInTheDocument();
  });

  it("lists what will go before the person confirms", async () => {
    answers(200, { preview: true,
      removed: { phone: false, providers: ["google"], authenticator: false, passkeys: 1, recovery_codes: false, calendar_links: 2, browser_alerts: 1 } });
    render(<NotMePage />);
    expect(await screen.findByText("unlink these sign-in providers: google;")).toBeInTheDocument();
    expect(screen.getByText("remove newly added passkeys: 1;")).toBeInTheDocument();
    expect(screen.getByText("switch off newly made calendar links: 2;")).toBeInTheDocument();
    expect(screen.getByText("switch off browser notifications in every browser;")).toBeInTheDocument();
    expect(screen.queryByText("unlink your phone number;")).not.toBeInTheDocument();
  });

  it("names ended invitations, the older calendar links that stay and what staff should look at", async () => {
    answers(200, { ...RESULT, check_spaces: true, removed: { phone: false, providers: [], authenticator: false, passkeys: 0,
      recovery_codes: false, calendar_links: 0, older_calendar_links: 3, browser_alerts: 0, staff_invitations: 2 } });
    render(<NotMePage />);
    expect(await screen.findByText("end open staff invitations sent from your account: 2;")).toBeInTheDocument();
    expect(screen.getByText(/Older calendar links still work: 3\./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText(/Look through the staff invitations, API clients, devices and report schedules/)).toBeInTheDocument();
    expect(screen.getByText(/We ended open staff invitations sent from your account: 2\./)).toBeInTheDocument();
  });

  it("says what was taken back and what a space could not change yet", async () => {
    answers(200, { ...RESULT, closing_later: true, removed: { phone: false, providers: [], authenticator: false,
      passkeys: 0, recovery_codes: false, staff_roles: 1 } });
    render(<NotMePage />);
    await screen.findByText("take back staff roles given by invitations sent from your account: 1;");
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText(/We took back staff roles given by invitations sent from your account: 1\./)).toBeInTheDocument();
    expect(screen.getByText(/A space could not be changed just now\./)).toBeInTheDocument();
  });

  it("shows no such reminder to a member", async () => {
    answers(200, { ...RESULT, check_spaces: false });
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    await screen.findByRole("heading", { level: 1, name: "Your account is secured" });
    expect(screen.queryByText(/You have a role in a space/)).not.toBeInTheDocument();
  });

  it("says that an account waiting for deletion gets a restore mail", async () => {
    fetchMock.mockImplementation((_url, init) => json(200, JSON.parse(init.body).preview
      ? { preview: true, deletion_pending: true, email_restored: true, sign_in_link: false }
      : { ...RESULT, deletion_pending: true, email_restored: true }));
    render(<NotMePage />);
    expect(await screen.findByText(/a link that restores this account, which is about to be deleted;/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText(/We emailed you a link that restores it/)).toBeInTheDocument();
    expect(screen.queryByText(/code to choose a new password/)).not.toBeInTheDocument();
  });

  it.each([
    ["another account has the address", { email_restored: false }, /This address can't come back/],
    ["the account has no address", { email_restored: null, password_reset_requested: false }, /sign you out on every device/],
  ])("promises no mail for an account waiting for deletion when %s", async (_why, answer, also) => {
    fetchMock.mockImplementation((_url, init) => json(200, JSON.parse(init.body).preview
      ? { preview: true, deletion_pending: true, sign_in_link: false, ...answer }
      : { ...RESULT, deletion_pending: true, sign_in_link: null, ...answer, password_reset_requested: false }));
    const { container } = render(<NotMePage />);
    expect(await screen.findByText(/no email can go out for it, so only the platform administrator can keep it/)).toBeVisible();
    expect(screen.getByText(also)).toBeVisible();
    expect(container).not.toHaveTextContent(/email you a link|until you set a new one/);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Your account is still about to be deleted" })).toBeVisible();
    expect(screen.getByText(/Ask the platform administrator now to give your account an e-mail address/)).toBeVisible();
    expect(container).not.toHaveTextContent(/Your account is secured|After you sign in/);
    await expectNoA11yViolations(container);
  });

  it.each([null, false])("sends the person to the administrator when nothing can be mailed (address back: %s)", async restored => {
    const answer = { password_reset_requested: false, sign_in_link: null, deletion_pending: false, email_restored: restored };
    fetchMock.mockImplementation((_url, init) => json(200, JSON.parse(init.body).preview
      ? { preview: true, ...answer, sign_in_link: false } : { ...RESULT, ...answer }));
    const { container } = render(<NotMePage />);
    expect(await screen.findByText(/so only the platform administrator can help you back in/)).toBeVisible();
    expect(container).not.toHaveTextContent(/email you a code to choose|email a link|until you set a new one/);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText(/Ask the platform administrator to help you back in/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Choose a new password" })).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/We emailed you|After you sign in/);
    await expectNoA11yViolations(container);
  });

  it("never calls an account that was linked to another one secured", async () => {
    answers(200, { preview: true, linked_elsewhere: true });
    const { container } = render(<NotMePage />);
    expect(await screen.findByRole("heading", { level: 1, name: "This account was linked to another one" })).toBeVisible();
    expect(screen.getByText(/tell the platform administrator now/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Secure my account" })).not.toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("says a sign-in link was sent where password sign-in is off", async () => {
    answers(200, { ...RESULT, password_reset_requested: false, sign_in_link: "sent" });
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText(/we emailed you a link that signs you in once/)).toBeInTheDocument();
    expect(screen.queryByText(/code to choose a new password/)).not.toBeInTheDocument();
  });

  it("spends a sign-in link only on the click, with cookies", async () => {
    window.history.replaceState(null, "", "/security/not-me#signin=one.time");
    answers(400, { detail: "raw", code: "security_alert_used" });
    render(<NotMePage />);
    expect(window.location.hash).toBe("");
    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This link was already used or has expired.");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body)).toEqual({ sign_in_token: "one.time" });
  });

  it("starts the superadmin session when the link was made on the server", async () => {
    window.history.replaceState(null, "", "/security/not-me#signin=host.link");
    vi.stubGlobal("location", Object.create(window.location, { replace: { value: replace },
      pathname: { value: "/security/not-me" }, search: { value: "" }, hash: { value: "#signin=host.link" } }));
    answers(200, { access: "a.b.c", surface: "platform", user: {} });
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/mfa?context=platform"));
    expect(getAccessToken("platform")).toBe("a.b.c");
    expect(getAccessToken("person")).not.toBe("a.b.c");
  });

  it("says which sign-in methods were removed", async () => {
    answers(200, { ...RESULT,
      removed: { phone: true, providers: ["google"], authenticator: false, passkeys: 2, recovery_codes: false } });
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByText("We unlinked your phone number.")).toBeInTheDocument();
    expect(screen.getByText("We unlinked these sign-in providers: google.")).toBeInTheDocument();
    expect(screen.getByText("We removed newly added passkeys: 2.")).toBeInTheDocument();
    expect(screen.queryByText("We removed your recovery codes.")).not.toBeInTheDocument();
  });

  it("shows plain copy for a used link and lets the person try again", async () => {
    answers(400, { detail: "raw", code: "security_alert_used" });
    render(<NotMePage />);
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This link was already used or has expired.");
    expect(screen.getByRole("alert")).not.toHaveTextContent("security_alert_used");
    await waitFor(() => { expect(screen.getByRole("button", { name: "Secure my account" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Secure my account" })).not.toHaveAttribute("aria-disabled"); });
  });

  it("explains an incomplete link and never posts", async () => {
    window.history.replaceState(null, "", "/security/not-me");
    vi.resetModules(); // a fresh page load: no token held from an earlier test
    const { NotMePage: FreshPage } = await import("./NotMePage");
    render(<FreshPage />);
    expect(screen.getByRole("heading", { level: 1, name: "This link is incomplete" })).toBeVisible();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

// Decision 2263d: the alert that goes to the address an account had brings that address back.
describe("NotMePage for a changed e-mail address", () => {
  const open = async (restored: boolean, planned = restored) => {
    answers(200, { ...RESULT, preview: true, email_restored: planned, removed: { phone: false, providers: [], authenticator: false, passkeys: 0, recovery_codes: false } });
    render(<NotMePage />);
    expect(await screen.findByText(planned ? "bring back this e-mail address;" : /This address can't come back, because another account confirmed it by now/)).toBeVisible();
    if (!planned) {
      expect(screen.queryByText("bring back this e-mail address;")).toBeNull();
      expect(screen.getByText(/email a link that signs you in once to this address/)).toBeVisible();
    }
    answers(200, { ...RESULT, password_reset_requested: restored, email_restored: restored, sign_in_link: restored ? null : "sent" });
    fireEvent.click(screen.getByRole("button", { name: "Secure my account" }));
  };

  it("says before and after that the address comes back", async () => {
    await open(true);
    expect(await screen.findByText("Your account uses this e-mail address again.")).toBeVisible();
  });

  it.each([false, true])("says so when another account has the address by now (first seen after the button: %s)", async planned => {
    await open(false, planned);
    expect(await screen.findByText(/Another account confirmed this e-mail address by now/)).toBeVisible();
    expect(screen.getByText(/We emailed a link that signs you in once to this address/)).toBeVisible();
    expect(screen.queryByText(/Choose a new password from the reset page/)).toBeNull();
  });
});
