import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { NoticeDesk } from "./NoticeDesk";
import { noticeKeys } from "./api";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn().mockResolvedValue({ count: 0, next: null, results: [] }),
}));

it("marks both public and member boards stale after staff posts a notice", async () => {
  const client = new QueryClient();
  const keys = [noticeKeys.public("lab"), noticeKeys.member(7)];
  keys.forEach(key => client.setQueryData(key, []));
  render(<QueryClientProvider client={client}><NoticeDesk makerspaceId={7} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "New room hours" } });
  fireEvent.click(screen.getByRole("button", { name: "Post notice" }));
  await waitFor(() => expect(keys.every(key => client.getQueryState(key)?.isInvalidated)).toBe(true));
});
