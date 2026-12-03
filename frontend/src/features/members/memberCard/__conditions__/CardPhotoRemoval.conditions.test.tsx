import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../../../lib/api";
import { CardPhotoUpload } from "../CardPhotoUpload";
import { memberCardKey } from "../api";

vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(),
  memberRequest: vi.fn<typeof memberRequest>(),
}));

it("explains member card photo removal and only sends DELETE after confirmation", async () => {
  const request = vi.mocked(memberRequest);
  request.mockResolvedValue(undefined);
  const cache = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  render(<QueryClientProvider client={cache}><CardPhotoUpload makerspaceId={7} photoSet consentAt={null} /></QueryClientProvider>);
  const remove = screen.getByRole("button", { name: "Remove photo" });
  fireEvent.click(remove);
  let dialog = screen.getByRole("dialog", { name: "Remove card photo?" });
  expect(dialog).toHaveAccessibleDescription("This removes the photo from your member card. You can upload a new one at any time.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(remove);
  dialog = screen.getByRole("dialog", { name: "Remove card photo?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove photo" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: memberCardKey(7) }));
  expect(request).toHaveBeenCalledExactlyOnceWith("/member/makerspaces/7/member-card/photo", { method: "DELETE" });
});
