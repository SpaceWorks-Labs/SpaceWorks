import { expect, it } from "vitest";
import picker from "../../../components/photo-crop/PhotoPicker.tsx?raw";
import photo from "./ProfilePhotoPanel.tsx?raw";
import gate from "../username/ChooseUsernameGate.tsx?raw";

it("uses the design tokens for the inactive picker, removal action and modal shadow", () => {
  expect(picker).not.toContain("opacity-60");
  expect(photo).toContain("desk-button-danger-outline");
  expect(gate).toContain("shadow-overlay");
  expect(gate).not.toContain("shadow-lg");
});
