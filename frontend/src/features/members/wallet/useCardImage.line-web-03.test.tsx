import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { memberRequestBlob } from "../../../lib/api";
import { useCardImage, type MyCard } from "./api";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), memberRequestBlob: vi.fn() }));

it("revokes the previous card image on refresh and the current image on unmount", async () => {
  const create = vi.fn().mockReturnValueOnce("blob:first").mockReturnValueOnce("blob:second");
  const revoke = vi.fn();
  const native = URL;
  vi.stubGlobal("URL", class extends native {
    static createObjectURL = create;
    static revokeObjectURL = revoke;
  });
  try {
    vi.mocked(memberRequestBlob).mockResolvedValueOnce(new Blob(["old"])).mockResolvedValueOnce(new Blob(["new"]));
    const client = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    const card = { id: 1, kind: "member_card" } as MyCard;
    const view = renderHook(() => useCardImage(card, "front", true), { wrapper });
    await waitFor(() => expect(view.result.current.data).toBe("blob:first"));
    await act(async () => { await view.result.current.refetch(); });
    await waitFor(() => expect(view.result.current.data).toBe("blob:second"));
    expect(revoke).toHaveBeenCalledWith("blob:first");
    view.unmount();
    expect(revoke).toHaveBeenLastCalledWith("blob:second");
  } finally { vi.unstubAllGlobals(); }
});
