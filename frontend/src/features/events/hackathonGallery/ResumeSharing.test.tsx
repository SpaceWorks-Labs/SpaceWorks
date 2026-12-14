import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ResumeSharing } from "./ResumeSharing";

vi.mock("./api", () => ({ useSharing: () => ({
  consents: { data: { sponsors: [], count: 1, results: [{ id: 1, sponsor_name: "Acme", asset_id: 9,
    filename: "engineering-resume.pdf", state: "revoked" }] } }, mutate: {},
}) }));

it("names the résumé on a recorded consent even when it is no longer ready", () => {
  render(<ResumeSharing scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} readyResumes={[]} />);
  expect(screen.getByText("engineering-resume.pdf")).toBeVisible();
  expect(screen.queryByText(/Résumé 9/)).toBeNull();
});
