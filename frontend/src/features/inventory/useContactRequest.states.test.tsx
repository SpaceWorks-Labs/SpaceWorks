import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useContactRequest } from "./useContactRequest";
import type { RequestDraft } from "./useRequestDraft";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), tenantPublicRequest }));

const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>{children}</QueryClientProvider>;
function useHarness(enabled: boolean, start: Partial<Record<"name" | "email" | "phone" | "code", string>> = {}) {
  const [contactName, setContactName] = useState(start.name ?? "");
  const [contactEmail, setContactEmail] = useState(start.email ?? "");
  const [contactPhone, setContactPhone] = useState(start.phone ?? "");
  const [emailCode, setEmailCode] = useState(start.code ?? "");
  const draft = { contactName, setContactName, contactEmail, setContactEmail, contactPhone, setContactPhone, emailCode, setEmailCode } as unknown as RequestDraft;
  return useContactRequest("lab", draft, enabled);
}
beforeEach(() => { tenantPublicRequest.mockReset(); tenantPublicRequest.mockResolvedValue(undefined); });

describe("account-less contact request", () => {
  it("account-less checkout off: no contact form and the request is always ready", () => {
    const { result } = renderHook(() => useHarness(false), { wrapper });
    expect(result.current.details).toBeUndefined();
    expect(result.current.ready).toBe(true);
    expect(result.current.payload).toEqual({});
  });

  it("on: not ready until name, email, phone and a 6-digit code are all given", () => {
    const { result } = renderHook(() => useHarness(true, { name: "Asha", email: "a@x.test", phone: "999", code: "123" }), { wrapper });
    expect(result.current.ready).toBe(false);
    act(() => result.current.details!.onCodeChange("12 34-56"));
    expect(result.current.ready).toBe(true);
    expect(result.current.payload).toEqual({ contact_name: "Asha", contact_phone: "999", contact_email: "a@x.test", email_code: "123456" });
  });

  it("sends the email code to the trimmed address and says it was sent", async () => {
    const { result } = renderHook(() => useHarness(true, { email: " a@x.test " }), { wrapper });
    act(() => result.current.details!.onSendCode());
    await waitFor(() => expect(result.current.details!.codeSent).toBe(true));
    expect(tenantPublicRequest).toHaveBeenCalledWith("lab", "/public/lab/requests/email-code", { method: "POST", body: JSON.stringify({ email: "a@x.test" }) });
  });

  it("a refused code request exposes the reason, and editing the email clears it", async () => {
    tenantPublicRequest.mockRejectedValue(new Error("Too many codes requested."));
    const { result } = renderHook(() => useHarness(true, { email: "a@x.test" }), { wrapper });
    act(() => result.current.details!.onSendCode());
    await waitFor(() => expect(result.current.details!.codeError).toBe("Too many codes requested."));
    act(() => result.current.details!.onEmailChange("b@x.test"));
    await waitFor(() => expect(result.current.details!.codeError).toBeUndefined());
  });
});
