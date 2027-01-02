import { render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { publicV1Request, staffRequest, setAccessToken } = vi.hoisted(() => ({
  publicV1Request: vi.fn(), staffRequest: vi.fn(), setAccessToken: vi.fn(),
}));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request, staffRequest, setAccessToken }));
vi.mock("../../components/layouts", () => ({
  CenteredCardLayout: ({ title, body, primary }: { title: string; body: ReactNode; primary?: { label: string } }) => <main><h1>{title}</h1>{body}<p>{primary?.label}</p></main>,
}));

const PENDING = { slug: "supabase", kind: "supabase", nonce: "n-1", intent: "signin", returnTo: "/m/forge/member", upstream: "google" };

async function page() {
  vi.resetModules();
  const { HostedIdpCallbackPage } = await import("./HostedIdpCallbackPage");
  return render(<HostedIdpCallbackPage />);
}

describe("/auth/supabase/callback", () => {
  const replace = vi.fn();
  beforeEach(() => {
    publicV1Request.mockReset();
    staffRequest.mockReset();
    setAccessToken.mockReset();
    replace.mockReset();
    window.sessionStorage.clear();
    vi.stubGlobal("location", { ...window.location, replace, pathname: "/auth/supabase/callback", search: "",
      hash: "#access_token=sb-token&token_type=bearer" });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("exchanges the fragment token once, stores the session and returns to the starting page", async () => {
    window.sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify(PENDING));
    publicV1Request.mockResolvedValue({ access: "access-1", user: {}, outcome: "existing" });
    await page();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/m/forge/member"));
    expect(publicV1Request).toHaveBeenCalledOnce();
    expect(publicV1Request).toHaveBeenCalledWith("/auth/social/hosted/supabase/exchange", expect.objectContaining({
      body: JSON.stringify({ token: "sb-token", nonce: "n-1", surface: "member" }) }));
    expect(setAccessToken).toHaveBeenCalledWith("access-1", "person");
    expect(window.sessionStorage.getItem("spaceworks.hosted.pending")).toBeNull();
  });

  it("links instead of signing in when the attempt was a link", async () => {
    window.sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify({ ...PENDING, intent: "link" }));
    staffRequest.mockResolvedValue({ provider: "oidc:supabase" });
    await page();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/m/forge/member"));
    expect(staffRequest).toHaveBeenCalledWith("/auth/social/hosted/supabase/link", expect.anything());
    expect(publicV1Request).not.toHaveBeenCalled();
    expect(setAccessToken).not.toHaveBeenCalled();
  });

  it("says it is linking while the link runs (screens-08-r2 F8)", async () => {
    window.sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify({ ...PENDING, intent: "link" }));
    staffRequest.mockReturnValue(new Promise(() => undefined));
    await page();
    expect(screen.getByRole("heading", { name: "Linking your account…" })).toBeInTheDocument();
    expect(screen.queryByText("Signing you in…")).toBeNull();
    expect(screen.queryByText("Finishing sign-in with Supabase…")).toBeNull();
  });

  it("says a failed link is a link, not a sign-in (screens-08 F19)", async () => {
    window.sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify({ ...PENDING, intent: "link" }));
    staffRequest.mockRejectedValue(new Error("Already linked elsewhere."));
    await page();
    expect(await screen.findByRole("heading", { name: "Couldn't link that account" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Already linked elsewhere.");
    expect(screen.getByText("Back to your account")).toBeInTheDocument();
    expect(screen.queryByText("Back to sign in")).toBeNull();
  });

  it("explains a failed exchange once and never re-sends the single-use token", async () => {
    window.sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify(PENDING));
    publicV1Request.mockRejectedValue(new Error("Sign-in service unavailable."));
    await page();
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in service unavailable.");
    expect(screen.queryByRole("button", { name: /retry|try again/i })).toBeNull();
    expect(publicV1Request).toHaveBeenCalledOnce();
    expect(setAccessToken).not.toHaveBeenCalled();
  });

  it("refuses a callback this tab did not start, without calling the server", async () => {
    await page();
    expect(await screen.findByRole("alert")).toHaveTextContent("Start again from the sign-in page.");
    expect(publicV1Request).not.toHaveBeenCalled();
  });
});
