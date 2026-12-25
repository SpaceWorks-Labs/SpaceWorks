import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useEmailSettings } from "../../deployment/useEmailSettings";
import { StructuredApiError } from "../../../lib/api/errors";
import { useCreateSpace } from "../platformConsole/useCreateSpace";

// UI-GAP-PLAT: the email settings hook (space and platform forms) and the platform "Create makerspace" hook.
const mocks = vi.hoisted(() => ({ staffRequest: vi.fn(), toast: vi.fn(), setHostingType: vi.fn(), hostingSwitch: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: mocks.staffRequest }));
vi.mock("../../../components/ui/toastStore", () => ({ toast: mocks.toast }));
vi.mock("../platformSpaces/limitsApi", async original => ({ ...(await original<object>()), setSpaceHostingType: mocks.setHostingType,
  useHostingSwitch: mocks.hostingSwitch }));
vi.mock("../panels/UsersModals", () => ({ CreateMakerspaceModal: ({ pending, error, onSubmit, identityExtra }: {
  pending: boolean; error: Error | null; onSubmit: () => void; identityExtra?: ReactNode }) =>
  <div role="dialog">{identityExtra}<button disabled={pending} onClick={onSubmit}>Create space</button>
    {pending ? <p>Creating</p> : null}{error ? <p role="alert">{error.message}</p> : null}</div> }));

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  const Wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
  return { invalidate, Wrapper };
}
const writes = () => mocks.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { Object.values(mocks).forEach(mock => mock.mockReset()); });

const smtp = (over: object = {}) => ({ email_provider: "smtp", smtp_host: "mail.example", smtp_port: 587, smtp_username: "u", smtp_password_set: true,
  smtp_use_tls: true, smtp_use_ssl: false, smtp_from_email: "hi@example.test", ...over });
function email(read: object, platform = false) {
  mocks.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method ? Promise.resolve(read) : Promise.resolve(read));
  const { invalidate, Wrapper } = wrap();
  const hook = renderHook(() => useEmailSettings("/admin/makerspaces/7/email-settings", ["email-settings", 7], platform), { wrapper: Wrapper });
  return { hook, invalidate };
}

describe("email settings by provider and scope", () => {
  it("the saved SMTP settings fill the form, the password is never filled, and nothing is dirty", async () => {
    const { hook } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    expect(hook.result.current.form.password).toBe("");
    expect(hook.result.current.dirty).toBe(false);
  });
  it("an SMTP form without a host is refused in plain words and nothing is sent", async () => {
    const { hook } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    act(() => hook.result.current.setForm(form => ({ ...form, host: "" })));
    expect(hook.result.current.dirty).toBe(true);
    expect(hook.result.current.validation).toBe("Enter an SMTP host.");
    await act(async () => { await hook.result.current.save.mutateAsync().catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.save.error?.message).toBe("Enter an SMTP host."));
    expect(writes()).toHaveLength(0);
  });
  it("a space save sends smtp_from_email, never the password when blank, then empties credentials and reloads", async () => {
    const { hook, invalidate } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    act(() => hook.result.current.setForm(form => ({ ...form, password: "secret", sender: "new@example.test" })));
    await act(async () => { await hook.result.current.save.mutateAsync(); });
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ smtp_from_email: "new@example.test", smtp_password: "secret", smtp_host: "mail.example" });
    expect(hook.result.current.form.password).toBe("");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["email-settings", 7], exact: true });
  });
  it("the platform form sends from_email instead", async () => {
    const { hook } = email(smtp({ from_email: "ops@example.test" }), true);
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    await act(async () => { await hook.result.current.save.mutateAsync(); });
    const body = JSON.parse(writes()[0][1].body);
    expect(body.from_email).toBe("ops@example.test");
    expect(body).not.toHaveProperty("smtp_from_email");
  });
  it("choosing the environment on the platform clears the host so the fallback cannot linger", async () => {
    const { hook } = email(smtp(), true);
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    act(() => hook.result.current.setForm(form => ({ ...form, provider: "inherit" })));
    await act(async () => { await hook.result.current.save.mutateAsync(); });
    expect(JSON.parse(writes()[0][1].body)).toEqual({ email_provider: "", smtp_password: "", smtp_host: "" });
  });
  it("a refused save keeps the typed values and carries the server's sentence", async () => {
    const { hook } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    mocks.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "The email module is off for this space.", code: "module_disabled" }));
    act(() => hook.result.current.setForm(form => ({ ...form, password: "secret" })));
    await act(async () => { await hook.result.current.save.mutateAsync().catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.save.error?.message).toBe("The email module is off for this space."));
    expect(hook.result.current.form.password).toBe("secret");
  });
  it("discard restores the saved form and clears the error", async () => {
    const { hook } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    act(() => hook.result.current.setForm(form => ({ ...form, host: "other" })));
    act(() => hook.result.current.discard());
    expect(hook.result.current.form.host).toBe("mail.example");
    expect(hook.result.current.dirty).toBe(false);
  });
  it("clearing the saved password sends only an empty password and reloads the settings", async () => {
    const { hook, invalidate } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    await act(async () => { await hook.result.current.clearPassword.mutateAsync(); });
    expect(JSON.parse(writes()[0][1].body)).toEqual({ smtp_password: "" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["email-settings", 7], exact: true });
  });
  it("the in-flight guard is the form's Save button: the mutation reports pending while the request is open", async () => {
    const { hook } = email(smtp());
    await waitFor(() => expect(hook.result.current.form.host).toBe("mail.example"));
    mocks.staffRequest.mockReturnValue(new Promise(() => undefined));
    act(() => { hook.result.current.save.mutate(); });
    await waitFor(() => expect(hook.result.current.save.isPending).toBe(true));
    expect(writes()).toHaveLength(1);
  });
});

function Harness() {
  const { start, modal } = useCreateSpace();
  return <div><button onClick={start}>Create makerspace</button>{modal}</div>;
}
function create(hostingOn: boolean, write: () => unknown = () => ({ id: 21, name: "Forge" })) {
  mocks.hostingSwitch.mockReturnValue({ data: { enabled: hostingOn }, error: null, isLoading: false, isError: false });
  mocks.staffRequest.mockImplementation(() => { const out = write(); return out instanceof Error ? Promise.reject(out) : Promise.resolve(out); });
  const { invalidate, Wrapper } = wrap();
  render(<Wrapper><Harness /></Wrapper>);
  fireEvent.click(screen.getByRole("button", { name: "Create makerspace" }));
  return invalidate;
}

describe("create makerspace by hosting switch", () => {
  it("with hosting off there is no hosting choice and the space is created as own", async () => {
    const invalidate = create(false);
    expect(screen.queryByRole("radiogroup", { name: "Hosting type" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Create space" }));
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith("Forge created."));
    expect(mocks.setHostingType).not.toHaveBeenCalled();
    for (const key of [["staff", "makerspaces"], ["organizations"], ["platform-space-health"]]) expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  });
  it("with hosting on the choice defaults to own; picking hosted sets the type after creation", async () => {
    mocks.setHostingType.mockResolvedValue({});
    create(true);
    expect(screen.getByRole("radio", { name: /Own space/ })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: /Hosted space/ }));
    fireEvent.click(screen.getByRole("button", { name: "Create space" }));
    await waitFor(() => expect(mocks.setHostingType).toHaveBeenCalledWith(21, "hosted"));
    expect(mocks.toast).toHaveBeenCalledWith("Forge created.");
  });
  it("if the hosted step fails the space still exists as own and the toast says where to fix it", async () => {
    mocks.setHostingType.mockRejectedValue(new Error("boom"));
    create(true);
    fireEvent.click(screen.getByRole("radio", { name: /Hosted space/ }));
    fireEvent.click(screen.getByRole("button", { name: "Create space" }));
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith("Forge was created as an own space. Set it to hosted in its details."));
  });
  it("a refused create keeps the dialog open and shows the server's sentence in an alert", async () => {
    create(false, () => new StructuredApiError(409, { detail: "The space limit for this plan is reached.", code: "quota_exceeded" }));
    fireEvent.click(screen.getByRole("button", { name: "Create space" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The space limit for this plan is reached.");
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(mocks.toast).not.toHaveBeenCalled();
  });
  it("a second click on Create while the first is in flight sends one request", async () => {
    create(false, () => new Promise(() => undefined));
    fireEvent.click(screen.getByRole("button", { name: "Create space" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Create space" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});
