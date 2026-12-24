import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { EmailTransportFields } from "./EmailTransportFields";
import { emailForm, emailValidation } from "./emailSettings";
import { useEmailSettings } from "./useEmailSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

let server: Record<string, unknown>;
beforeEach(() => {
  server = { email_provider: "smtp", smtp_host: "old.example", smtp_port: 587, smtp_username: "u", smtp_password_set: true, smtp_use_tls: true, smtp_use_ssl: false, from_email: "hi@example.test" };
  staffRequest.mockReset().mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      const { smtp_password, ...body } = JSON.parse(String(init.body));
      server = { ...server, ...body, ...(smtp_password === undefined ? {} : { smtp_password_set: Boolean(smtp_password) }) };
    }
    return { ...server };
  });
});
function open() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, ...renderHook(() => useEmailSettings("/admin/platform/email-settings", ["platform-email"], true), { wrapper }) };
}

it("Clear password keeps a host that was typed and not saved (screens-06 F13)", async () => {
  const { result } = open();
  await waitFor(() => expect(result.current.form.host).toBe("old.example"));
  act(() => result.current.setForm(form => ({ ...form, host: "new.example" })));
  await act(async () => { await result.current.clearPassword.mutateAsync(); });
  await waitFor(() => expect(result.current.settings.data?.smtp_password_set).toBe(false));
  expect(result.current.form.host).toBe("new.example");
  expect(result.current.dirty).toBe(true);
  await act(async () => { await result.current.save.mutateAsync(); });
  expect(server.smtp_host).toBe("new.example");
  await waitFor(() => expect(result.current.dirty).toBe(false));
});

it("an untouched form still follows a change made elsewhere, also after a save", async () => {
  const { result, client } = open();
  await waitFor(() => expect(result.current.form.host).toBe("old.example"));
  act(() => result.current.setForm(form => ({ ...form, password: "secret" })));
  await act(async () => { await result.current.save.mutateAsync(); });
  expect(result.current.form.password).toBe("");
  server = { ...server, smtp_host: "elsewhere.example" };
  await act(async () => { await client.invalidateQueries(); });
  await waitFor(() => expect(result.current.form.host).toBe("elsewhere.example"));
});

it("a From value that is not an address is refused before it is sent", () => {
  const form = { ...emailForm(), provider: "smtp" as const, host: "mail.example" };
  expect(emailValidation({ ...form, sender: "abc" })).toBe("Enter a verified sender email address.");
  expect(emailValidation({ ...form, sender: "desk@lab.example" })).toBeNull();
  render(<EmailTransportFields form={form} onChange={vi.fn()} platform disabled={false} />);
  expect(screen.getByLabelText("From email")).toHaveAttribute("type", "email");
});
