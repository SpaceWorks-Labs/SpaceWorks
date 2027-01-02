import { mkdir, writeFile } from "node:fs/promises";

try {
  const revisions = [process.env.COMMIT_REF, process.env.SPACEWORKS_BUILD_REVISION]
    .filter((value) => value !== undefined);
  if (revisions.some((value) => value.length !== 40 || !/^[0-9a-f]{40}$/.test(value))
    || new Set(revisions).size > 1) {
    throw new Error("Invalid or conflicting revisions");
  }
  const directory = new URL("../dist/.well-known/", import.meta.url);
  await mkdir(directory, { recursive: true });
  const target = new URL("spaceworks-deployment.json", directory);
  await writeFile(target, JSON.stringify({ revision: revisions[0] ?? null }) + "\n", { flag: "wx" });
  process.stdout.write("Wrote frontend deployment metadata.\n");
} catch {
  process.stderr.write("Could not write deployment metadata: check revision configuration and build output.\n");
  process.exitCode = 1;
}
