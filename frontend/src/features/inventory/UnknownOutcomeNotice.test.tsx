import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../test/announcer";
import { ordinaryEntry } from "./ordinaryRequestFence";
import { UnknownOutcomeNotice } from "./UnknownOutcomeNotice";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<typeof import("../../lib/api")>()), memberRequest }));
afterEach(() => memberRequest.mockReset());

const notice = () => <StrictMode><LiveAnnouncer><UnknownOutcomeNotice scope="lab" ordinary={ordinaryEntry("lab")} makerspaceId={3}
  historyHref="/member/history" admitted={() => true} /></LiveAnnouncer></StrictMode>;
const SENTENCE = "The previous request may have been submitted. Review your borrowing history before making another.";

// aud-a11y-r2 F5: the notice speaks its sentence, never its buttons; the alert speaks for itself; rows are summed up.
it("says the sentence once, and nothing more when the history fails to load", async () => {
  memberRequest.mockRejectedValue(new Error("offline"));
  render(notice());
  const log = listenToAnnouncer();
  await waitFor(() => expect(log.said).toEqual([SENTENCE]));
  fireEvent.click(screen.getByRole("button", { name: "Load my borrowing history" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("History is unavailable.");
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(log.said).toEqual([SENTENCE]);
});

it("sums the loaded history up in one short line, without reading the rows", async () => {
  memberRequest.mockResolvedValue({ results: [{ id: 4, status: "returned", created_at: "2026-12-01T10:00:00Z" }] });
  render(notice());
  const log = listenToAnnouncer();
  fireEvent.click(screen.getByRole("button", { name: "Load my borrowing history" }));
  await waitFor(() => expect(log.said).toEqual([SENTENCE, "1 earlier request loaded."]));
});
