import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render as renderView, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { notifySessionCleared } from "../../lib/api/sessionContext";
import { MemberAuthPanel } from "./MemberAuthPanel";

const { publicV1Request, staffRequest, setAccessToken, captureProvider } = vi.hoisted(() => ({
  publicV1Request: vi.fn(), staffRequest: vi.fn(), setAccessToken: vi.fn(), captureProvider: vi.fn(),
}));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request, staffRequest, setAccessToken }));
vi.mock("../auth/SocialSignInButtons", () => ({
  SocialSignInButtons: ({ captureIntent }: { captureIntent?: () => () => boolean }) => {
    captureProvider(captureIntent);
    return null;
  },
}));
beforeEach(() => {
  publicV1Request.mockReset(); staffRequest.mockReset(); setAccessToken.mockReset(); captureProvider.mockReset();
  publicV1Request.mockImplementation((path: string) => Promise.resolve(path === "/config" ? {} : { access: "verification", surface: "verification_only" }));
});

function render(element: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderView(element, { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
}

function typeCredentials() {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.test" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a-strong-password" } });
}

function defer<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(settle => { resolve = settle; });
  return { promise, resolve };
}

it.each(["unmount", "makerspace", "account"])("P4-10 ignores a password result after %s changes", async (kind) => {
  const login = defer<object>();
  const done = vi.fn();
  publicV1Request.mockImplementation((path: string) => path === "/auth/login" ? login.promise : Promise.resolve({}));
  const view = render(<MemberAuthPanel makerspaceSlug="first" onAuthenticated={done} />);
  typeCredentials();
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  if (kind === "unmount") view.unmount();
  if (kind === "makerspace") view.rerender(<MemberAuthPanel makerspaceSlug="second" onAuthenticated={done} />);
  if (kind === "account") act(() => notifySessionCleared("person"));

  await act(async () => login.resolve({ access: "stale" }));

  expect(setAccessToken).not.toHaveBeenCalled();
  expect(done).not.toHaveBeenCalled();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("P4-10 keeps the newer submit pending after an older request finishes", async () => {
  const older = defer<object>();
  const newer = defer<object>();
  const responses = [older.promise, newer.promise];
  const done = vi.fn();
  publicV1Request.mockImplementation((path: string) => path === "/auth/login" ? responses.shift() : Promise.resolve({}));
  const view = render(<MemberAuthPanel makerspaceSlug="first" onAuthenticated={done} />);
  typeCredentials();
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  view.rerender(<MemberAuthPanel makerspaceSlug="second" onAuthenticated={done} />);
  typeCredentials();
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  await act(async () => older.resolve({ access: "stale" }));

  expect(setAccessToken).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Password")).toBeDisabled();
  await act(async () => newer.resolve({ access: "current" }));
  expect(setAccessToken).toHaveBeenCalledExactlyOnceWith("current", "person");
  expect(done).toHaveBeenCalledTimes(1);
});

it.each(["login", "signup"])("P4-11 freezes fields and deduplicates repeated %s submissions", async (mode) => {
  const route = mode === "signup" ? "/auth/member-sign-up" : "/auth/login";
  publicV1Request.mockImplementation((path: string) => path === route ? new Promise(() => {}) : Promise.resolve(path.startsWith("/handles/check?") ? { available: true, suggestion: "member" } : {}));
  const view = render(<MemberAuthPanel onAuthenticated={vi.fn()} />);
  if (mode === "signup") fireEvent.click(screen.getByRole("radio", { name: "Create account" }));
  typeCredentials();
  if (mode === "signup") {
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Member" } });
    await waitFor(() => { expect(screen.getByRole("button", { name: "Create account" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Create account" })).not.toHaveAttribute("aria-disabled"); });
  }
  const form = view.container.querySelector("form")!;
  act(() => {
    fireEvent.submit(form);
    fireEvent.submit(form);
  });
  expect(publicV1Request.mock.calls.filter(([path]) => path === route)).toHaveLength(1);
  expect(screen.getByLabelText("Email")).toBeDisabled();
  expect(screen.getByLabelText("Password")).toBeDisabled();
  expect(screen.getByRole("radio", { name: "Create account" })).toBeDisabled();
  if (mode === "signup") expect(screen.getByLabelText("Name")).toBeDisabled();
});

it.each(["password", "mode", "unmount"])("P4-14 invalidates a Google callback after %s changes", (kind) => {
  publicV1Request.mockImplementation((path: string) => path === "/auth/login" ? new Promise(() => {}) : Promise.resolve({}));
  const view = render(<MemberAuthPanel onAuthenticated={vi.fn()} />);
  const captured = captureProvider.mock.lastCall?.[0]?.();
  expect(captured?.()).toBe(true);
  if (kind === "password") {
    typeCredentials();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  } else if (kind === "mode") {
    fireEvent.click(screen.getByRole("radio", { name: "Create account" }));
  } else {
    view.unmount();
  }
  expect(captured?.()).toBe(false);
});

it.each(["confirm", "resend"])("P4-17 discards verification %s after an account switch", async (action) => {
  const outstanding = defer<object>();
  staffRequest.mockReturnValue(outstanding.promise);
  const done = vi.fn();
  render(<MemberAuthPanel onAuthenticated={done} />);
  typeCredentials();
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: "Verify your email" });
  if (action === "confirm") fireEvent.change(screen.getByLabelText("Verification code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: action === "confirm" ? "Verify email" : "Resend code" }));
  expect(staffRequest).toHaveBeenCalledTimes(1);
  act(() => notifySessionCleared("person"));
  await act(async () => outstanding.resolve({}));

  expect(done).not.toHaveBeenCalled();
  expect(screen.queryByRole("heading", { name: "Verify your email" })).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("P4-18 invalidates a pending sign-up when the server disables member accounts", async () => {
  const config = defer<object>();
  const signup = defer<object>();
  publicV1Request.mockImplementation((path: string) => path === "/config" ? config.promise
    : path === "/auth/member-sign-up" ? signup.promise : Promise.resolve(path.startsWith("/handles/check?") ? { available: true, suggestion: "member" } : {}));
  const view = render(<MemberAuthPanel onAuthenticated={vi.fn()} />);
  fireEvent.click(screen.getByRole("radio", { name: "Create account" }));
  typeCredentials();
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Member" } });
  await waitFor(() => { expect(screen.getByRole("button", { name: "Create account" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Create account" })).not.toHaveAttribute("aria-disabled"); });
  fireEvent.submit(view.container.querySelector("form")!);
  expect(publicV1Request.mock.calls.filter(([path]) => path === "/auth/member-sign-up")).toHaveLength(1);

  await act(async () => config.resolve({ member_accounts: { enabled: false } }));
  // The config is shared server state; its observers are notified on the query client's next tick.
  await waitFor(() => expect(screen.queryByRole("radio", { name: "Create account" })).not.toBeInTheDocument());
  await act(async () => signup.resolve({}));

  expect(screen.getByLabelText("Password")).toHaveValue("");
  expect(screen.queryByRole("radio", { name: "Create account" })).not.toBeInTheDocument();
  expect(screen.queryByText(/We sent a 6-digit code to your email/)).not.toBeInTheDocument();
});

it("ignores repeated Enter submissions while email verification is pending", async () => {
  staffRequest.mockImplementation(() => new Promise(() => {}));
  const view = render(<MemberAuthPanel onAuthenticated={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.test" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "password" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("heading", { name: "Verify your email" })).toBeVisible();
  fireEvent.change(screen.getByLabelText("Verification code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify email" }));
  await waitFor(() => expect(screen.getByRole("button", { name: /Please wait/ })).toBeDisabled());
  fireEvent.submit(view.container.querySelector("form")!);
  fireEvent.submit(view.container.querySelector("form")!);
  expect(staffRequest).toHaveBeenCalledTimes(1);
  expect(staffRequest).toHaveBeenCalledWith("/auth/email-verification/confirm", { method: "POST", body: JSON.stringify({ code: "123456" }) });
});

it("persona-fx-public F12: opens on Create account when asked, and after sign-up says to type the 6-digit code with the email kept", async () => {
  publicV1Request.mockImplementation((path: string) => Promise.resolve(path.startsWith("/handles/check?") ? { available: true, suggestion: "member" } : {}));
  const view = render(<MemberAuthPanel onAuthenticated={vi.fn()} initialMode="signup" />);
  expect(screen.getByRole("radio", { name: "Create account" })).toBeChecked();
  typeCredentials();
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Member" } });
  await waitFor(() => expect(screen.getByRole("button", { name: "Create account" })).not.toHaveAttribute("aria-disabled"));
  fireEvent.submit(view.container.querySelector("form")!);
  expect(await screen.findByText("We sent a 6-digit code to your email. Sign in, then type the code.")).toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveValue("member@example.test");
});
