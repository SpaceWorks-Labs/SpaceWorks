import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { i18n } from "../../../lib/i18n";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PhotoConsent } from "../memberCard/PhotoConsent";
import { JoinPhotoField } from "./JoinPhotoField";

it("rejects non-image files before cropping or uploading and resets the picker", () => {
  const onFile = vi.fn();
  render(<JoinPhotoField required={false} file={null} consent={false} onFile={onFile} onConsent={vi.fn()} />);
  const field = screen.getByLabelText("Choose a photo");
  fireEvent.change(field, { target: { files: [new File(["content"], "document.pdf", { type: "application/pdf" })] } });
  expect(screen.getByRole("alert")).toHaveTextContent("Choose a PNG, JPEG or WebP photo.");
  expect(onFile).toHaveBeenLastCalledWith(null);
  expect(field).toHaveValue("");
});

it("uses the active locale for photo-storage consent", () => {
  const locale = i18n.locale;
  const message = "I agree to my photo being stored privately for my member card and for staff to check it at the door. It is never shown publicly.";
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId(message)]: "J’accepte le stockage privé de ma photo." } });
  const view = render(<PhotoConsent context="join" checked={false} onChange={vi.fn()} />);
  try {
    expect(screen.getByRole("checkbox", { name: "J’accepte le stockage privé de ma photo." })).not.toBeChecked();
  } finally { view.unmount(); i18n.activate(locale); }
});
