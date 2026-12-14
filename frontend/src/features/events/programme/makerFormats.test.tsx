import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { UploadEditor } from "../hackathonSubmissions/UploadEditor";
import { uploadProjectFile } from "../hackathonSubmissions/upload";
import { makerUploadGroups } from "./makerFormats";

vi.mock("../hackathonSubmissions/upload", () => ({ uploadProjectFile: vi.fn() }));

it("infers the 3D-print group for a binary STL and leaves variant detection to the server", async () => {
  const upload = vi.mocked(uploadProjectFile);
  upload.mockResolvedValue({ asset_id: 9 } as Awaited<ReturnType<typeof uploadProjectFile>>);
  const file = new File([new Uint8Array(84)], "fixture.STL", { type: "application/octet-stream" });
  render(<UploadEditor scope={{ accountId: 3, makerspaceId: 5, eventId: 7, teamId: 8 }} allowedOrigins={[]}
    options={makerUploadGroups()} onUploaded={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Project file"), { target: { files: [file] } });
  expect(screen.getByLabelText("File category")).toHaveValue("fab-3dprint");
  expect(screen.queryByLabelText("File format")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Upload file" }));
  await waitFor(() => expect(upload).toHaveBeenCalledWith(expect.objectContaining({ file, spec: { group: "fab-3dprint", subtype: "auto" } })));
});
