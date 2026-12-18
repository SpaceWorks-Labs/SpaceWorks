import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { brandKitKey, useSaveBrandKit, useSaveLogo, type SpaceBrandKit } from "../brandApi";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), client, invalidate };
}

it("rejects a save until the brand kit is loaded and a logo until the space is known", async () => {
  const { result } = setup(() => ({ kit: useSaveBrandKit(7, undefined), logo: useSaveLogo(7, undefined) }));
  await act(async () => {
    await expect(result.current.kit.mutateAsync({ heading_font: "Outfit" })).rejects.toThrow("The brand kit has not loaded yet.");
    await expect(result.current.logo.mutateAsync(new Blob(["logo"]))).rejects.toThrow("The space is not known yet.");
  });
  expect(request).not.toHaveBeenCalled();
});

it("writes the current revision and invalidates design and space brand-kit reads", async () => {
  const { result, client } = setup(() => useSaveBrandKit(7, { makerspace_id: 3, revision: 5 } as SpaceBrandKit));
  const design = brandKitKey(7, 3);
  const another = brandKitKey(8, 3);
  client.setQueryData(design, { revision: 5 });
  client.setQueryData(another, { revision: 5 });
  request.mockResolvedValue({ revision: 6 });
  await act(async () => { await result.current.mutateAsync({ heading_font: "Outfit", saved_colours: ["#223344"] }); });
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/makerspaces/3/card-brand-kit", { method: "PUT", body: JSON.stringify({
    expected_revision: 5, heading_font: "Outfit", saved_colours: ["#223344"],
  }) });
  expect(client.getQueryState(design)?.isInvalidated).toBe(true);
  expect(client.getQueryState(another)?.isInvalidated).toBe(true);
});

it.each([
  [409, "invalid", { revision: ["Someone else changed the brand kit. Reload to see their changes."] }, "Someone else changed the brand kit. Reload to see their changes."],
  [403, "permission_denied", { detail: "You do not have permission to perform this action." }, "You do not have permission to perform this action."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  [400, "invalid", { heading_font: ["Choose a font from the card font library."] }, "Choose a font from the card font library."],
  [503, "service_unavailable", { detail: "Brand kit unavailable." }, "Brand kit unavailable."],
] as const)("keeps a %s %s brand-kit refusal available while reloading the kit", async (status, code, body, message) => {
  const { result, invalidate } = setup(() => useSaveBrandKit(7, { makerspace_id: 3, revision: 5 } as SpaceBrandKit));
  request.mockRejectedValue(new StructuredApiError(status, { ...body, code }));
  await act(async () => {
    await expect(result.current.mutateAsync({ heading_font: "Outfit" })).rejects.toMatchObject({ status, code, message });
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["card-design-brand-kit"] });
});
