import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const backend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../backend");

/** Ensure the E2E admin account exists (idempotent) using the backend's own models. */
export default function globalSetup() {
  execFileSync("python", ["-m", "app.seeds.e2e_admin"], { cwd: backend, stdio: "inherit" });
}
