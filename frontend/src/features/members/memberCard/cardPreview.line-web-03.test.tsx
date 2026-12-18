import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { memberRequestBlob } from "../../../lib/api";
import { useCardPreview } from "./api";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), memberRequestBlob: vi.fn() }));
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;

it("tells the member when a popup was blocked before fetching a private PDF", async () => {
  const { result } = renderHook(() => useCardPreview(1), { wrapper });
  act(() => result.current.mutate(null));
  await waitFor(() => expect(result.current.error?.message).toBe("Allow pop-ups to open your card preview."));
  expect(memberRequestBlob).not.toHaveBeenCalled();
});

it("hands the private PDF to the tab already opened by the click and schedules cleanup", async () => {
  const native = URL;
  const revoke = vi.fn();
  const create = vi.fn(() => "blob:preview");
  vi.stubGlobal("URL", class extends native { static createObjectURL = create; static revokeObjectURL = revoke; });
  const setTimeout = vi.spyOn(window, "setTimeout");
  try {
    const replace = vi.fn();
    const tab = { closed: false, close: vi.fn(), location: { replace } } as unknown as Window;
    vi.mocked(memberRequestBlob).mockResolvedValueOnce(new Blob(["pdf"]));
    const { result } = renderHook(() => useCardPreview(1), { wrapper });
    act(() => result.current.mutate(tab));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("blob:preview"));
    const scheduled = setTimeout.mock.calls.findIndex(([, delay]) => delay === 60_000);
    const cleanup = setTimeout.mock.calls[scheduled]?.[0];
    if (scheduled >= 0) window.clearTimeout(setTimeout.mock.results[scheduled].value);
    expect(cleanup).toEqual(expect.any(Function));
    if (typeof cleanup === "function") cleanup();
    expect(revoke).toHaveBeenCalledWith("blob:preview");
  } finally { setTimeout.mockRestore(); vi.unstubAllGlobals(); }
});
