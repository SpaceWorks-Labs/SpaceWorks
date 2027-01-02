import { render, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { announcerRegion } from "../../test/announcer";
import { MoveReadinessNotice } from "./MoveReadinessNotice";

const REFUSAL = "This server cannot move a space yet";

it("has the refusal read once when the answer arrives, by the region that was already there", async () => {
  const view = (encryptionOn?: boolean) => <LiveAnnouncer><MoveReadinessNotice encryptionOn={encryptionOn} /></LiveAnnouncer>;
  const { container, rerender } = render(view());
  const region = announcerRegion(container);
  expect(region).toBeEmptyDOMElement();
  rerender(view(false));
  await waitFor(() => expect(region).toHaveTextContent(REFUSAL));
  rerender(view(false));
  expect(region.textContent?.split(REFUSAL)).toHaveLength(2);
  expect(container.querySelector('[role="status"][aria-live="off"]')).toHaveTextContent(REFUSAL);
});
