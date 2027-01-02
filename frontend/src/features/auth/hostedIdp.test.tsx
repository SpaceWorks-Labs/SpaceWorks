import { fireEvent, render as rtlRender, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SocialSignInButtons } from "./SocialSignInButtons";
import { hostedFailureMessage, hostedProviders, SUPABASE_CALLBACK_PATH, takePending, takeSupabaseFragment } from "./hostedIdp";
import type { SocialConfig } from "./socialSdk";

// The sign-in config is server state shared through TanStack Query; each render gets a fresh cache.
const render = (ui: ReactElement) => rtlRender(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const { publicV1Request, staffRequest, setAccessToken, firebaseAuth } = vi.hoisted(() => ({
  publicV1Request: vi.fn(),
  staffRequest: vi.fn(),
  setAccessToken: vi.fn(),
  firebaseAuth: {
    initializeAuth: vi.fn(() => ({})), getAuth: vi.fn(() => ({})), signInWithPopup: vi.fn(), signOut: vi.fn(() => Promise.resolve()),
    signInWithRedirect: vi.fn(), getRedirectResult: vi.fn(), browserSessionPersistence: {}, browserPopupRedirectResolver: {},
    GoogleAuthProvider: vi.fn(), GithubAuthProvider: vi.fn(), FacebookAuthProvider: vi.fn(), TwitterAuthProvider: vi.fn(),
    OAuthProvider: vi.fn(),
  },
}));

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request, staffRequest, setAccessToken }));
vi.mock("./socialSdk", async () => {
  const actual = await vi.importActual<typeof import("./socialSdk")>("./socialSdk");
  return { ...actual, completeOidcBrowserCallback: vi.fn().mockResolvedValue(null) };
});
vi.mock("firebase/app", () => ({ getApps: () => [], initializeApp: vi.fn(() => ({ name: "app" })) }));
vi.mock("firebase/auth", () => firebaseAuth);

const CONFIG: SocialConfig = {
  "oidc:supabase": { enabled: true, display_name: "Supabase", client_id: "authenticated", issuer: "https://abcd.supabase.co/auth/v1",
    kind: "supabase", project_url: "https://abcd.supabase.co", upstream_providers: ["google", "github"] },
  "oidc:firebase": { enabled: true, display_name: "Firebase", client_id: "demo", issuer: "https://securetoken.google.com/demo",
    kind: "firebase", project_id: "demo", api_key: "AIzaKey", auth_domain: "demo.firebaseapp.com", upstream_providers: ["google"] },
  "oidc:campus": { enabled: true, display_name: "Campus SSO", client_id: "c", issuer: "https://idp.example" },
};

describe("hosted identity providers", () => {
  const assign = vi.fn();
  beforeEach(() => {
    publicV1Request.mockReset();
    staffRequest.mockReset();
    setAccessToken.mockReset();
    firebaseAuth.signInWithPopup.mockReset();
    window.sessionStorage.clear();
    vi.stubGlobal("location", { ...window.location, assign, origin: "http://localhost:3000", pathname: "/member", search: "", hash: "" });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("reads only enabled Supabase and Firebase rows from the public config", () => {
    const rows = hostedProviders(CONFIG);
    expect(rows.map(row => [row.slug, row.kind, row.upstream])).toEqual([
      ["supabase", "supabase", ["google", "github"]], ["firebase", "firebase", ["google"]]]);
  });

  it("renders hosted buttons on the member surface only, and keeps generic OIDC separate", async () => {
    publicV1Request.mockResolvedValue({ social_auth: CONFIG });
    const { unmount } = render(<SocialSignInButtons surface="member" onSuccess={vi.fn()} />);
    expect(await screen.findByRole("button", { name: "Continue with Google (Supabase)" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Continue with GitHub (Supabase)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue with Firebase" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue with Campus SSO" })).toBeInTheDocument();
    unmount();
    render(<SocialSignInButtons surface="staff" onSuccess={vi.fn()} />);
    expect(await screen.findByRole("button", { name: "Continue with Campus SSO" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Supabase|Firebase/ })).not.toBeInTheDocument();
  });

  it("Supabase leaves for the hosted authorize URL with a remembered one-time nonce", async () => {
    publicV1Request.mockImplementation(async (path: string) => path === "/config" ? { social_auth: CONFIG } : { nonce: "n-1" });
    render(<SocialSignInButtons surface="member" onSuccess={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue with GitHub (Supabase)" }));
    await waitFor(() => expect(assign).toHaveBeenCalledOnce());
    const target = new URL(assign.mock.calls[0][0] as string);
    expect(target.origin + target.pathname).toBe("https://abcd.supabase.co/auth/v1/authorize");
    expect(target.searchParams.get("provider")).toBe("github");
    expect(target.searchParams.get("redirect_to")).toBe(`http://localhost:3000${SUPABASE_CALLBACK_PATH}`);
    expect(publicV1Request).toHaveBeenCalledWith("/auth/social/nonce", expect.objectContaining({
      body: expect.stringContaining('"provider":"oidc:supabase"') }));
    expect(takePending("supabase")).toMatchObject({ slug: "supabase", nonce: "n-1", intent: "signin", returnTo: "/member" });
    expect(takePending("supabase")).toBeNull(); // read once
  });

  it("Firebase loads its SDK on press, posts the ID token and signs the member in", async () => {
    const onSuccess = vi.fn();
    firebaseAuth.signInWithPopup.mockResolvedValue({ user: { getIdToken: async () => "fb-token" } });
    publicV1Request.mockImplementation(async (path: string) => {
      if (path === "/config") return { social_auth: CONFIG };
      if (path === "/auth/social/nonce") return { nonce: "n-2" };
      return { access: "access", user: {}, outcome: "existing" };
    });
    render(<SocialSignInButtons surface="member" onSuccess={onSuccess} />);
    expect(firebaseAuth.initializeAuth).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Continue with Firebase" }));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(expect.objectContaining({ access: "access" })));
    expect(publicV1Request).toHaveBeenCalledWith("/auth/social/hosted/firebase/exchange", expect.objectContaining({
      method: "POST", credentials: "include", body: JSON.stringify({ token: "fb-token", nonce: "n-2", surface: "member" }) }));
    expect(firebaseAuth.signOut).toHaveBeenCalled();
  });

  it("shows a refused Firebase sign-in as an alert", async () => {
    firebaseAuth.signInWithPopup.mockRejectedValue({ code: "auth/popup-closed-by-user" });
    publicV1Request.mockImplementation(async (path: string) => path === "/config" ? { social_auth: CONFIG } : { nonce: "n" });
    render(<SocialSignInButtons surface="member" onSuccess={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue with Firebase" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Firebase sign-in was cancelled or failed.");
  });

  it("never shows a raw network or SDK message", () => {
    expect(hostedFailureMessage(new TypeError("Failed to fetch"))).toBe("Identity-provider sign-in failed.");
    expect(hostedFailureMessage({ code: "auth/internal-error", message: "Firebase: Error" })).toBe("Identity-provider sign-in failed.");
  });

  it("clears the Supabase fragment from the address bar as soon as it is read", () => {
    const replaceState = vi.spyOn(window.history, "replaceState");
    vi.stubGlobal("location", { ...window.location, pathname: SUPABASE_CALLBACK_PATH, search: "",
      hash: "#access_token=sb-token&token_type=bearer&expires_in=3600" });
    expect(takeSupabaseFragment()).toEqual({ token: "sb-token", error: "" });
    expect(replaceState).toHaveBeenCalledWith(window.history.state, "", SUPABASE_CALLBACK_PATH);
  });
});
