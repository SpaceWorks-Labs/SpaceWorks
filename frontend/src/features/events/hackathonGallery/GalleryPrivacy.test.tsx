import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { GalleryPrivacy } from "./GalleryPrivacy";

const { mutate } = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./api", () => ({ useGalleryConsent: () => ({
  query: { data: { version: 5, metadata_public: true, asset_ids: [3], link_ids: [] } }, mutate: { mutate },
}) }));

it("retains approved files when public consent is re-saved and keeps withdrawal separate", () => {
  render(<GalleryPrivacy scope={{ actorId: 1, makerspaceId: 2, eventId: 4 }} teamId={5} snapshotId={6} leader
    items={[{ id: 3, kind: "asset", label: "Earlier design" }, { id: 4, kind: "asset", label: "New design" }]} />);
  const publication = within(screen.getByRole("group", { name: "Leader’s publication choice" }));
  const withdrawal = within(screen.getByRole("group", { name: "Choose items to make private" }));
  expect(publication.getByRole("checkbox", { name: /Earlier design/ })).toBeChecked();
  expect(withdrawal.getByRole("checkbox", { name: "Earlier design" })).not.toBeChecked();
  fireEvent.click(withdrawal.getByRole("checkbox", { name: "Earlier design" }));
  fireEvent.click(publication.getByRole("checkbox", { name: /I approve/ }));
  fireEvent.click(publication.getByRole("button", { name: "Save public selection" }));
  expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ version: 5, fields: expect.objectContaining({ asset_ids: [3] }) }), expect.anything());
  fireEvent.click(publication.getByRole("checkbox", { name: /Earlier design/ }));
  expect(screen.getByText("Saving will make the unchecked items private.")).toBeVisible();
});
